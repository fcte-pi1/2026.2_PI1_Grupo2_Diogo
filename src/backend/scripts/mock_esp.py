#!/usr/bin/env python3
"""ESP32 falsa: simula uma corrida 4x4 para a tela Labirinto do front-end.

Serve os mesmos endpoints do firmware (/api/maze e /api/nav/status), no mesmo
formato, e o robô percorre um labirinto fixo, descobrindo as paredes célula a
célula. Não precisa de robô, de banco nem de dependências além do Python.

Como usar (a partir de src/backend):

    python scripts/mock_esp.py                 # corrida de 2 min 40 s
    python scripts/mock_esp.py --duracao 30    # corrida mais rápida, para testar

    MICROMOUSE_ESP_BASE_URL=http://127.0.0.1:8081 uvicorn app.main:app

O front consulta o backend em /api/telemetry/maze/live e /mission/live, e o
backend repassa para a URL em MICROMOUSE_ESP_BASE_URL. Para repetir a corrida
sem reiniciar o script: curl -X POST http://127.0.0.1:8081/api/mock/reiniciar

Com --api, o script também age como o robô perante o backend: abre uma corrida
(POST /api/sessions), envia a telemetria a cada segundo (POST /api/telemetry) e
a finaliza (POST /api/sessions/<id>/finish). Assim o banco ganha uma corrida de
verdade, que aparece nas telas Dashboard, Histórico e Relatórios:

    python scripts/mock_esp.py --api http://127.0.0.1:8000
"""

import argparse
import json
import threading
import time
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

# Labirinto de verdade (que o robô ainda não conhece). x cresce para a direita e
# y para cima, como no firmware: (0, 0) é o canto inferior esquerdo, e a linha
# de cima do desenho é y = 3. A parede entre (1,1) e (1,0) (quarta linha de
# '+') nunca chega a ser observada na corrida.
MAZE_ASCII = """\
+---+---+---+---+
|   |       |   |
+   +---+   +   +
|           |   |
+   +---+   +   +
|   |       |   |
+   +---+   +   +
|   |           |
+---+---+---+---+
"""

LARGURA = ALTURA = 4
INICIO = (0, 0)
OBJETIVO = (3, 3)
DIRECAO_INICIAL = "N"

# Rota da exploração (célula a célula). Dois becos: (0,3) e (1,3); em cada um o
# robô volta de ré. Chega ao objetivo por baixo, de (3,2), virado para o norte.
ROTA = [
    (0, 0), (0, 1), (0, 2), (0, 3), (0, 2), (1, 2), (2, 2), (2, 3),
    (1, 3), (2, 3), (2, 2), (2, 1), (2, 0), (3, 0), (3, 1), (3, 2), (3, 3),
]

# Bits das máscaras de cada célula: norte, leste, sul, oeste.
N, L, S, O = 1, 2, 4, 8
VETOR = {"N": (0, 1), "L": (1, 0), "S": (0, -1), "O": (-1, 0)}
BIT = {"N": N, "L": L, "S": S, "O": O}
OPOSTA = {"N": "S", "S": "N", "L": "O", "O": "L"}
FRACAO_OBSERVANDO = 0.4  # parte de cada passo em que o robô só observa
CELULA_CM = 18.0
RAIO_RODA_CM = 1.1       # roda de 22 mm de diâmetro
BATERIA_INICIAL_PCT = 100.0
BATERIA_CONSUMIDA_PCT = 7.0  # consumo da corrida oficial


def ler_paredes(ascii_maze: str) -> set[tuple[int, int, str]]:
    """Converte o desenho em (x, y, lado) das paredes, dos dois lados de cada uma."""
    linhas = ascii_maze.splitlines()
    paredes = set()
    for linha in range(ALTURA):
        y = ALTURA - 1 - linha
        celulas, acima, abaixo = linhas[2 * linha + 1], linhas[2 * linha], linhas[2 * linha + 2]
        for x in range(LARGURA):
            if celulas[4 * x] == "|":
                paredes.add((x, y, "O"))
            if celulas[4 * x + 4] == "|":
                paredes.add((x, y, "L"))
            if acima[4 * x + 2] == "-":
                paredes.add((x, y, "N"))
            if abaixo[4 * x + 2] == "-":
                paredes.add((x, y, "S"))
    return paredes


PAREDES = ler_paredes(MAZE_ASCII)


def direcao_do_passo(i: int) -> str:
    """Direção do deslocamento do passo i, de ROTA[i] para ROTA[i + 1]."""
    (x0, y0), (x1, y1) = ROTA[i], ROTA[i + 1]
    return next(d for d, (dx, dy) in VETOR.items() if (x0 + dx, y0 + dy) == (x1, y1))


def estado_apos(k: int) -> dict:
    """Mapa e navegação depois de k passos concluídos (0 <= k <= len(ROTA) - 1)."""
    conhecidas = [[0] * LARGURA for _ in range(ALTURA)]
    presentes = [[0] * LARGURA for _ in range(ALTURA)]
    visitadas = [[0] * LARGURA for _ in range(ALTURA)]

    def conhecer(x, y, lado):
        parede = (x, y, lado) in PAREDES
        vx, vy = VETOR[lado]
        for cx, cy, bit in ((x, y, BIT[lado]), (x + vx, y + vy, BIT[OPOSTA[lado]])):
            if 0 <= cx < LARGURA and 0 <= cy < ALTURA:
                conhecidas[cy][cx] |= bit
                if parede:
                    presentes[cy][cx] |= bit

    # As paredes da borda já são conhecidas desde o início.
    for lado in "NLSO":
        for x in range(LARGURA):
            for y in range(ALTURA):
                vx, vy = VETOR[lado]
                if not (0 <= x + vx < LARGURA and 0 <= y + vy < ALTURA):
                    conhecer(x, y, lado)

    direcao, passos, passos_re = DIRECAO_INICIAL, 0, 0
    for i in range(k + 1):
        x, y = ROTA[i]
        visitadas[y][x] = 1
        for lado in "NLSO":  # ao chegar, observa as quatro faces da célula
            conhecer(x, y, lado)
        if i < k:
            movimento = direcao_do_passo(i)
            passos += 1
            if movimento == OPOSTA[direcao]:
                passos_re += 1  # andar para trás, sem girar: é ré
            else:
                direcao = movimento
    return {
        "x": ROTA[k][0], "y": ROTA[k][1], "direcao": direcao,
        "passos": passos, "passosRe": passos_re,
        "celulas": [
            [[conhecidas[y][x], presentes[y][x], visitadas[y][x]] for x in range(LARGURA)]
            for y in range(ALTURA)
        ],
    }


class Corrida:
    def __init__(self, passo_s: float):
        self.passo_s = passo_s
        self.inicio = time.monotonic()
        self.lock = threading.Lock()

    def reiniciar(self):
        with self.lock:
            self.inicio = time.monotonic()

    def instantaneo(self) -> tuple[int, bool]:
        """Passos concluídos e se o robô está na fase de observação do passo."""
        with self.lock:
            decorrido = (time.monotonic() - self.inicio) / self.passo_s
        ultimo = len(ROTA) - 1
        k = min(int(decorrido), ultimo)
        return k, k < ultimo and (decorrido - k) < FRACAO_OBSERVANDO

    def mapa(self) -> dict:
        k, _ = self.instantaneo()
        e = estado_apos(k)
        return {
            "largura": LARGURA, "altura": ALTURA,
            "objetivo": {"x": OBJETIVO[0], "y": OBJETIVO[1]},
            "revisao": k + 1,
            "pose": {"x": e["x"], "y": e["y"], "direcao": e["direcao"]},
            "celulas": e["celulas"],
        }

    def missao(self) -> dict:
        k, observando = self.instantaneo()
        e = estado_apos(k)
        chegou = k == len(ROTA) - 1
        if chegou:
            estado, proxima = "OBJETIVO_ATINGIDO", e["direcao"]
        else:
            proxima = direcao_do_passo(k)
            re = proxima == OPOSTA[e["direcao"]]
            estado = "OBSERVANDO" if observando else ("RECUANDO" if re else "AVANCANDO")
        return {
            "estado": estado, "ativo": not chegou,
            "motivo": "objetivo_atingido" if chegou else "",
            "passos": e["passos"], "x": e["x"], "y": e["y"], "direcao": e["direcao"],
            "proximaDirecao": proxima, "estrategia": "goal", "retorno": "reverse",
            "direcaoInicial": DIRECAO_INICIAL, "poseConfiavel": True,
            "passosRe": e["passosRe"], "reHabilitada": True, "centralizacaoHabilitada": True,
            "ajusteAplicado": False, "centroEstimadoMm": None,
            "metaDeslocamentoMm": 180.0, "referenciaLateralMm": None,
        }


def chamar_api(base: str, caminho: str, corpo: dict):
    pedido = Request(
        base.rstrip("/") + caminho, data=json.dumps(corpo).encode(),
        headers={"Content-Type": "application/json"}, method="POST",
    )
    with urlopen(pedido, timeout=5) as resposta:
        return json.loads(resposta.read().decode())


def publicar_na_api(base: str, corrida: Corrida, passo_s: float):
    """Faz o papel do robô perante o backend: abre, alimenta e fecha uma corrida."""
    try:
        sessao = chamar_api(base, "/api/sessions", {"tipo": "4x4"})
    except (HTTPError, URLError) as erro:
        print(f"[api] não consegui abrir a corrida: {erro}")
        return
    print(f"[api] corrida {sessao['id']} aberta")
    corrida.reiniciar()  # mapa e telemetria começam juntos
    ultimo = len(ROTA) - 1
    duracao = ultimo * passo_s
    velocidade = CELULA_CM / (passo_s * (1 - FRACAO_OBSERVANDO))
    rpm = velocidade / (2 * 3.14159265 * RAIO_RODA_CM) * 60
    while True:
        k, observando = corrida.instantaneo()
        decorrido = min(time.monotonic() - corrida.inicio, duracao)
        parado = observando or k == ultimo
        x, y = ROTA[k]
        amostra = {
            "position": {"row": y, "col": x},
            "metrics": {
                "speed_cm_s": 0.0 if parado else round(velocidade, 2),
                "rpm": 0.0 if parado else round(rpm, 1),
                "battery_pct": round(BATERIA_INICIAL_PCT - BATERIA_CONSUMIDA_PCT * decorrido / duracao, 2),
            },
            "events": [],
            "generated_at": datetime.now(timezone.utc).isoformat(),
        }
        try:
            chamar_api(base, "/api/telemetry", amostra)
        except (HTTPError, URLError) as erro:
            print(f"[api] telemetria não enviada: {erro}")
        if k == ultimo:
            break
        time.sleep(1)
    try:
        chamar_api(base, f"/api/sessions/{sessao['id']}/finish", {"status": "concluido", "resultado": "sucesso"})
        print(f"[api] corrida {sessao['id']} finalizada")
    except (HTTPError, URLError) as erro:
        print(f"[api] não consegui finalizar a corrida: {erro}")


def criar_handler(corrida: Corrida):
    class Handler(BaseHTTPRequestHandler):
        def responder(self, corpo: dict, codigo: int = 200):
            dados = json.dumps(corpo).encode()
            self.send_response(codigo)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(dados)))
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(dados)

        def do_GET(self):
            rotas = {"/api/maze": corrida.mapa, "/api/nav/status": corrida.missao}
            if self.path in rotas:
                self.responder(rotas[self.path]())
            else:
                self.responder({"detail": "ESP32 falsa: use /api/maze ou /api/nav/status"}, 404)

        def do_POST(self):
            if self.path == "/api/mock/reiniciar":
                corrida.reiniciar()
                self.responder({"reiniciada": True})
            else:
                self.responder({"detail": "não encontrado"}, 404)

        def log_message(self, *_):  # o front consulta a cada segundo; sem ruído
            pass

    return Handler


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--porta", type=int, default=8081)
    parser.add_argument("--api", help="URL do backend; publica a corrida no banco (ex.: http://127.0.0.1:8000)")
    parser.add_argument("--duracao", type=float, default=160.0, help="duração da corrida em segundos (padrão 160 = 2 min 40 s)")
    args = parser.parse_args()
    if args.duracao <= 0:
        parser.error("--duracao deve ser positiva")

    passo = args.duracao / (len(ROTA) - 1)
    corrida = Corrida(passo)
    servidor = ThreadingHTTPServer((args.host, args.porta), criar_handler(corrida))
    print(f"ESP32 falsa em http://{args.host}:{args.porta} — {len(ROTA) - 1} passos de {passo:.1f} s, corrida de {args.duracao:.0f} s.")
    print(f"Backend: MICROMOUSE_ESP_BASE_URL=http://{args.host}:{args.porta} uvicorn app.main:app")
    if args.api:
        threading.Thread(target=publicar_na_api, args=(args.api, corrida, passo), daemon=True).start()
    try:
        servidor.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
