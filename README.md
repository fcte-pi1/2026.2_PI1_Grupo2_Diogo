# Micromouse — PI1 2026.2, Grupo 2

Robô autônomo **Micromouse** desenvolvido na disciplina Projeto Integrador 1 (FCTE/UnB, semestre 2026.2, prof. Diogo). O robô explora labirintos desconhecidos de 4x4, 8x4 e 12x4 células, encontra o caminho até o canto oposto e transmite telemetria em tempo real para um sistema web com banco de dados.

O projeto integra quatro frentes:

| Frente | O que foi feito | Onde está |
|---|---|---|
| Estruturas | Chassi, plataforma superior e suportes impressos em 3D | [docs 4.1](docs/4.1%20-%20Projeto%20conceitual%20de%20estruturas.md), [docs 7.1](docs/7.1%20-%20Testes%20de%20estrutura.md) |
| Energia | LiPo 2S, reguladores e monitoramento por INA219 | [`hw/`](hw/), [docs 4.2](docs/4.2%20-%20Projeto%20conceitual%20de%20energia.md) |
| Eletrônica | ESP32, driver TB6612FNG, motores N20 com encoder, VL53L0X e MPU-6050 | [`hw/`](hw/), [docs 4.3](docs/4.3%20-%20Projeto%20conceitual%20de%20hardware.md) |
| Software | Firmware (PlatformIO), API FastAPI + PostgreSQL e front-end React | [`src/`](src/), [docs 4.4](docs/4.4%20-%20Projeto%20conceitual%20de%20software.md) |

A equipe e os papéis de cada integrante estão no [Termo de Abertura do Projeto](docs/1%20-%20TAP.md#membros-da-equipe).

## Estrutura do repositório

```text
.
├── docs/                  # documentação do projeto (entregas 1 a 9) e figuras
│   └── figs/              # imagens usadas na documentação, por tipo de teste
├── hw/                    # esquema elétrico, diagrama de blocos e datasheets
├── mec/                   # projeto mecânico e estrutural
├── src/
│   ├── firmware/          # firmware do ESP32 (C++/Arduino, PlatformIO)
│   │   ├── docs/          # notas de cada versão do firmware (V4.7 a V4.9)
│   │   └── testes/        # resultados dos ensaios de bancada (CSV)
│   ├── backend/           # API FastAPI, banco PostgreSQL, scripts e testes
│   └── frontend/
│       └── web-micromouse/  # interface web (React + Vite)
├── test/                  # testes do firmware sem placa
│   ├── test_*/            # testes Unity (pio test -e native)
│   └── host/              # simulações com g++ (bash test/host/run.sh)
└── platformio.ini         # configuração de build do firmware
```

## Documentação

| # | Documento |
|---|---|
| 1 | [Termo de Abertura do Projeto (TAP)](docs/1%20-%20TAP.md) |
| 2 | [Requisitos](docs/2%20-%20Requisitos.md) |
| 3 | [EAP](docs/3%20-%20EAP.md) |
| 4.1 | [Projeto conceitual de estruturas](docs/4.1%20-%20Projeto%20conceitual%20de%20estruturas.md) |
| 4.2 | [Projeto conceitual de energia](docs/4.2%20-%20Projeto%20conceitual%20de%20energia.md) |
| 4.3 | [Projeto conceitual de hardware](docs/4.3%20-%20Projeto%20conceitual%20de%20hardware.md) |
| 4.4 | [Projeto conceitual de software](docs/4.4%20-%20Projeto%20conceitual%20de%20software.md) |
| 5 | [Cronograma](docs/5%20-%20Cronograma.md) |
| 6 | [Orçamento](docs/6%20-%20Orçamento.md) |
| 7.1 | [Testes de estrutura](docs/7.1%20-%20Testes%20de%20estrutura.md) |
| 7.2 | [Testes de energia](docs/7.2%20-%20Testes%20de%20energia.md) |
| 7.3 | [Testes de hardware](docs/7.3%20-%20Testes%20de%20hardware.md) |
| 7.4 | [Testes de software](docs/7.4%20-%20Testes%20de%20software.md) |
| 7.5 | [Testes de integração](docs/7.5%20-%20Testes%20de%20integração.md) ([PDF](docs/7.5%20-%20Testes%20de%20integração.pdf)) |
| 8 | [Avaliação de desempenho](docs/8%20-%20Avaliação%20de%20desempenho.md) ([PDF](docs/8%20-%20Avaliação%20de%20desempenho.pdf)) |
| 9 | [Relatório de encerramento](docs/9%20-%20Relatório%20de%20encerramento%20do%20projeto.md) ([PDF](docs/9%20-%20Relatório%20de%20encerramento%20do%20projeto.pdf)) |

## Como executar

Cada parte tem um README com o passo a passo completo. Resumo:

### Firmware

Requer [PlatformIO](https://platformio.org/). Na raiz do repositório:

```bash
pio run -e esp32dev               # compilar
pio run -e esp32dev -t upload     # gravar pelo USB
pio test -e native                # testes Unity da lógica, sem placa
bash test/host/run.sh             # simulações de navegação e movimento com g++
```

O robô cria a própria rede WiFi e serve o painel em `http://192.168.4.1`. Detalhes, versões e roteiro de validação: [src/firmware/README.md](src/firmware/README.md) e [src/firmware/docs/](src/firmware/docs/).

### Backend

```bash
cd src/backend
cp .env.example .env
docker compose up -d              # sobe PostgreSQL + API num contêiner
# ou, para desenvolver a API fora do contêiner:
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python -m uvicorn app.main:app --reload
```

A API fica em `http://127.0.0.1:8000` (Swagger em `/docs`). Sem o robô, `python scripts/mock_esp.py` simula uma corrida. Veja [src/backend/README.md](src/backend/README.md).

### Frontend

```bash
cd src/frontend/web-micromouse
npm ci
npm run dev                       # http://localhost:5173
npm run test:run                  # testes unitários (Vitest)
```

Veja [src/frontend/README.md](src/frontend/README.md).
