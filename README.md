# devops-api-flask: homelab Docker

API Flask com CI/CD auto-hospedado (Gitea Actions), em Docker Swarm atrás do Traefik, com Prometheus, Loki e Grafana.

Montei este ambiente como sandbox durante o estágio de DevOps na Defensoria Pública do Estado do Pará (jun a nov/2025), para praticar Docker Swarm, Traefik, GitLab CI, Gitea Actions e observabilidade em casa. Ambiente pessoal, sem dados nem configurações da Defensoria.

> **Status:** a fase Docker da API está encerrada e o repositório fica como registro. A continuação, com a mesma API migrada para Kubernetes (K3s), está em [theunrealryan/homelab-k8s](https://github.com/theunrealryan/homelab-k8s).

## Sumário

- [Linha do tempo](#linha-do-tempo)
- [Arquitetura](#arquitetura)
- [O que está versionado](#o-que-está-versionado)
- [A API](#a-api)
- [Rodar localmente](#rodar-localmente)
- [Deploy no Swarm](#deploy-no-swarm)
- [Pipelines de CI/CD](#pipelines-de-cicd)
- [Observabilidade](#observabilidade)
- [Lab: gargalo de banco de dados](#lab-gargalo-de-banco-de-dados)
- [Limitações conhecidas](#limitações-conhecidas)
- [Do Swarm para o Kubernetes](#do-swarm-para-o-kubernetes)
- [Licença](#licença)

## Linha do tempo

| Quando | O que entrou |
| --- | --- |
| jun/2025 | API Flask, Dockerfile e pipeline no GitLab CI (build, teste, deploy manual no Swarm e espelho do repositório para o GitHub) |
| ago/2025 | Pipeline no Gitea Actions: testes, build e push no Docker Hub, deploy no Swarm por SSH |
| set/2025 | Stack de observabilidade documentada: Prometheus, Loki, Grafana, cAdvisor, Node Exporter e Promtail |
| nov/2026 | [Lab independente de gargalo de banco de dados](labs/db-bottleneck/) adicionado ao repo, usado na palestra da live 24h Black Friday da LINUXtips |
| dez/2026 | Migração da API para Kubernetes em [homelab-k8s](https://github.com/theunrealryan/homelab-k8s); a fase Docker da API fica como registro |

## Arquitetura

O Traefik fica na borda: termina o TLS e descobre os serviços do Swarm pelas *labels*. O runner do Gitea Actions testa o código, publica a imagem e faz o deploy no nó *manager* por SSH. O Prometheus coleta métricas do Traefik, dos containers (cAdvisor) e dos hosts (Node Exporter); o Promtail envia os logs dos containers para o Loki; o Grafana consulta os dois.

```mermaid
flowchart TD
  subgraph Developer[Developer]
    D[git push]
  end

  subgraph Gitea[Gitea: Git + Actions]
    GS[Gitea Server]
    R[Runner]
  end

  subgraph Registry[Container Registry]
    CR[Docker Hub]
  end

  subgraph Swarm[Docker Swarm Cluster]
    M[Manager]
    T[Traefik Edge Router]
    A[Flask API Service]
  end

  subgraph Observability[Observability Stack]
    P[Prometheus]
    L[Loki]
    G[Grafana]
    NE[Node Exporter]
    CA[cAdvisor]
    PT[Promtail]
  end

  subgraph User[User]
    U[HTTPS Request]
  end

  D --> GS
  GS -->|trigger| R
  R -->|tests| R_T[pytest]
  R -->|build| R_B[docker build]
  R -->|push| CR
  R -->|ssh| M
  M -->|docker stack deploy| A

  U -->|HTTPS| T
  T --> A

  P -->|scrapes metrics| T
  P -->|scrapes metrics| CA
  P -->|scrapes metrics| NE
  PT -->|collects logs| L
  G -->|queries metrics| P
  G -->|queries logs| L
```

| Componente | Tecnologia | Papel |
| --- | --- | --- |
| Git e CI/CD | Gitea + Gitea Actions; GitLab CI na primeira versão | Testes, build, push e deploy a cada push na `main` |
| Borda | Traefik | Roteamento por *labels*, TLS e *service discovery* do Swarm |
| Aplicação | Python + Flask + gunicorn | API REST de tarefas |
| Orquestração | Docker Swarm | *Stacks*, *services*, *rolling update* e *rollback* |
| Observabilidade | Prometheus, Loki, Grafana, cAdvisor, Node Exporter, Promtail | Métricas e logs da plataforma |
| Testes | pytest + pytest-cov | Testes das rotas e cobertura |

### Diagrama de arquitetura

O fluxograma acima segue o código do `git push` até o deploy e a requisição até a API. O diagrama abaixo mostra onde cada peça roda: o Gitea e o registry fora do cluster, os serviços do Swarm, a rede *overlay* que eles compartilham e os volumes. Ele junta o que está versionado neste repositório com o que a seção [Observabilidade](#observabilidade) descreve das stacks que ficaram no host.

```mermaid
flowchart TB
  client["Cliente<br/>HTTPS em api.DOMINIO"]

  subgraph cicd["CI/CD"]
    gitea["Gitea Server"]
    runner["Runner do Gitea Actions<br/>pytest · docker build · push · SSH"]
    gitlab["GitLab CI<br/>primeira versão"]
  end

  hub[("Docker Hub<br/>devops-api-flask:latest")]
  glreg[("Registry do GitLab<br/>tag = SHA curto")]
  github[("GitHub<br/>espelho do repositório")]

  subgraph swarm["Cluster Docker Swarm"]
    net{{"Rede overlay externa<br/>web / traefik_proxy"}}

    subgraph manager["Nó manager"]
      stackdir["Stack no host<br/>STACK_DIR"]
      prom["Prometheus"]
      loki["Loki"]
      lokivol[("volume loki_data")]
      graf["Grafana<br/>data sources provisionados por arquivo"]
      grafvol[("volume grafana_data")]
    end

    traefik["Traefik<br/>TLS e rotas pelas labels do Swarm"]
    api["Serviço api<br/>Flask + gunicorn :5000<br/>réplicas (ex.: 3) · tarefas em memória"]

    subgraph global["Em cada nó"]
      cad["cAdvisor<br/>mode: global"]
      ne["Node Exporter<br/>mode: global"]
      pt["Promtail"]
    end
  end

  client -->|"HTTPS"| traefik
  traefik -->|":5000 pela overlay"| api

  gitea -->|"push na main"| runner
  runner -->|"push"| hub
  runner -->|"SSH: docker stack deploy"| stackdir
  stackdir -.->|"cria e atualiza"| api
  hub -.->|"pull"| api

  gitlab -->|"build com DinD"| glreg
  gitlab -->|"mirror por SSH"| github
  glreg -.->|"deploy manual: docker service update"| api

  prom -->|"scrape :8080"| traefik
  prom -->|"tasks.cadvisor :8080"| cad
  prom -->|"tasks.node-exporter :9100"| ne
  pt -->|"logs dos containers"| loki
  loki --> lokivol
  graf --> grafvol
  graf --> prom
  graf --> loki

  traefik --- net
  api --- net
  prom --- net
  cad --- net
  loki --- net
  graf --- net
```

Prometheus, Loki e Grafana ficam presos ao *manager* por `placement.constraints`; cAdvisor e Node Exporter rodam um por nó. A rede aparece com os dois nomes usados nos trechos deste README: `web` no exemplo da API e `traefik_proxy` na stack de observabilidade.

## O que está versionado

O repositório guarda a aplicação e os pipelines. A stack do Traefik e a de observabilidade viviam no próprio host do homelab (o pipeline faz deploy a partir de `<STACK_DIR>`) e não foram versionadas aqui; os trechos de configuração da seção [Observabilidade](#observabilidade) são a referência que ficou.

```
.
├─ .gitea/workflows/deploy.yml   # Pipeline do Gitea Actions (teste, build/push, deploy por SSH)
├─ .gitlab-ci.yml                # Pipeline do GitLab CI (build, teste, deploy manual, espelho no GitHub)
├─ labs/db-bottleneck/           # Lab da palestra na LINUXtips (Compose + Postgres + Valkey + k6)
├─ tests/test_api.py             # Testes do CRUD, do 400 e do 404
├─ app.py                        # API Flask
├─ Dockerfile                    # Imagem python:3.13-slim (por digest) com gunicorn
├─ docker-compose.yml            # Compose da primeira versão (imagem taskboard:dev + Postgres sem uso, ver Limitações)
├─ pyproject.toml
├─ pytest.ini
└─ requirements.txt
```

## A API

CRUD de tarefas em memória, servido pelo gunicorn na porta 5000.

| Método | Rota | Resposta |
| --- | --- | --- |
| `GET` | `/tasks` | Lista de tarefas |
| `POST` | `/tasks` | Cria uma tarefa; corpo `{"title": "..."}`; `400` sem título |
| `PUT` | `/tasks/<id>` | Atualiza `title` e `done`; `404` se o id não existe |
| `DELETE` | `/tasks/<id>` | Remove a tarefa; `404` se o id não existe |

As tarefas ficam numa lista Python dentro do processo. Reiniciar o container apaga tudo, e com mais de uma réplica cada uma responde com a sua própria lista.

## Rodar localmente

Com Python:

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt pytest pytest-cov
pytest
python app.py                    # servidor de desenvolvimento em http://localhost:5000
```

Com Docker:

```bash
docker build -t devops-api-flask:dev .
docker run --rm -p 5000:5000 devops-api-flask:dev
curl -X POST localhost:5000/tasks -H 'Content-Type: application/json' -d '{"title":"estudar k8s"}'
curl localhost:5000/tasks
```

## Deploy no Swarm

```bash
docker swarm init --advertise-addr <IP_MANAGER>
docker network create --driver=overlay --attachable web
docker stack deploy -c <COMPOSE_FILE> <STACK_NAME>
docker service scale <STACK_NAME>_api=3
docker service update --image <REGISTRY>/devops-api-flask:<TAG> <STACK_NAME>_api
docker service update --rollback <STACK_NAME>_api
```

No Swarm as *labels* do Traefik ficam em `deploy.labels`, e a API precisa estar na mesma *overlay network* do Traefik:

```yaml
services:
  api:
    image: <REGISTRY>/devops-api-flask:<TAG>
    networks:
      - web
    deploy:
      labels:
        - traefik.enable=true
        - traefik.http.routers.api.rule=Host(`api.<DOMINIO>`)
        - traefik.http.routers.api.entrypoints=websecure
        - traefik.http.routers.api.tls=true
        - traefik.http.services.api.loadbalancer.server.port=5000

networks:
  web:
    external: true
```

## Pipelines de CI/CD

### Gitea Actions (`.gitea/workflows/deploy.yml`)

Roda a cada push na `main`, em três jobs encadeados:

1. `test`: instala as dependências e roda o `pytest`.
2. `build-and-push`: gera a imagem e publica no Docker Hub com a tag `latest`. O `CACHE_BUSTER` recebe o `run_id` para forçar a camada de cópia a ser refeita.
3. `deploy`: conecta no *manager* por SSH, baixa a imagem e roda `docker stack deploy`.

Secrets usados: `DOCKERHUB_USERNAME`, `DOCKERHUB_TOKEN`, `SWARM_HOST`, `SWARM_USERNAME` e `SSH_PRIVATE_KEY`.

### GitLab CI (`.gitlab-ci.yml`)

Primeira versão do pipeline. O build usa Docker-in-Docker e publica no registry do GitLab com o SHA curto do commit como tag; o teste gera relatório de cobertura no formato Cobertura; o deploy (`docker service update`) é manual; o último estágio espelha o repositório no GitHub por SSH.

## Observabilidade

| Ferramenta | Coleta | Como |
| --- | --- | --- |
| Prometheus | Métricas | *Scraping* do Traefik, do cAdvisor (containers) e do Node Exporter (hosts) |
| Loki | Logs | Recebe o que o Promtail lê dos containers de cada nó |
| Grafana | Painéis | Usa Prometheus e Loki como *data sources*, provisionados por arquivo |

cAdvisor e Node Exporter rodam em modo `global` (um por nó). Prometheus, Loki e Grafana ficam presos ao *manager* por `placement.constraints`.

Trecho parcial da stack: não define Promtail, Node Exporter nem Traefik, citados acima.

```yaml
services:
  prometheus:
    image: prom/prometheus:latest
    volumes:
      - ./prometheus-data:/etc/prometheus
    command:
      - '--config.file=/etc/prometheus/prometheus.yml'
    networks:
      - traefik_proxy
    deploy:
      placement:
        constraints:
          - node.role == manager

  cadvisor:
    image: gcr.io/cadvisor/cadvisor:v0.51.0
    volumes:
      - /:/rootfs:ro
      - /var/run:/var/run:rw
      - /sys:/sys:ro
      - /var/lib/docker/:/var/lib/docker:ro
    networks:
      - traefik_proxy
    deploy:
      mode: global

  loki:
    image: grafana/loki:2.9.0
    volumes:
      - loki_data:/loki
    command: -config.file=/etc/loki/local-config.yaml
    networks:
      - traefik_proxy
    deploy:
      placement:
        constraints:
          - node.role == manager

  grafana:
    image: grafana/grafana:11.0.0
    volumes:
      - grafana_data:/var/lib/grafana
      - ./grafana-data/provisioning:/etc/grafana/provisioning
    networks:
      - traefik_proxy
    deploy:
      placement:
        constraints:
          - node.role == manager

networks:
  traefik_proxy:
    external: true

volumes:
  loki_data:
  grafana_data:
```

No `prometheus.yml`, os alvos em modo `global` são descobertos pelo DNS do Swarm (`tasks.<serviço>`), que devolve um registro por réplica:

```yaml
scrape_configs:
  - job_name: 'prometheus'
    static_configs:
      - targets: ['localhost:9090']

  - job_name: 'traefik'
    static_configs:
      - targets: ['traefik:8080']

  - job_name: 'cadvisor'
    dns_sd_configs:
      - names:
          - 'tasks.cadvisor'
        type: 'A'
        port: 8080
    metric_relabel_configs:
      - source_labels: [container_label_com_docker_swarm_service_name]
        target_label: service
        regex: (.+)
        replacement: '$1'

  - job_name: 'node-exporter'
    dns_sd_configs:
      - names:
          - 'tasks.node-exporter'
        type: 'A'
        port: 9100
```

## Lab: gargalo de banco de dados

[`labs/db-bottleneck`](labs/db-bottleneck/) é o lab da palestra "Funciona na minha máquina (grande): o paliativo do scale-up", da live 24h Black Friday da LINUXtips (nov/2026). Em Compose (Postgres, Valkey, API) mais k6 nativo, ele mede o efeito de aumentar a máquina, criar índice, usar cache e rodar migrações com e sem `lock_timeout`. Instruções e resultados medidos estão no [README do lab](labs/db-bottleneck/README.md).

## Limitações conhecidas

Ficaram como estavam no fim da fase Docker:

| Limitação | Efeito |
| --- | --- |
| Tarefas em memória | Dados somem no restart e divergem entre réplicas |
| Sem rota de *health check* | O orquestrador só sabe se o processo está de pé, não se a API responde |
| Deploy com a tag `latest` | O rollback não aponta para uma versão específica |
| `docker-compose.yml` usa a imagem `taskboard:dev` e sobe um Postgres que a API não usa | Sobra da primeira versão do projeto |
| `app.py` termina com `app.run(debug=True)` | O modo debug é do servidor de desenvolvimento (`python app.py`); o gunicorn da imagem não passa por ele |
| Dockerfile sem `USER` | O container roda como root |
| Stacks do Traefik e de observabilidade fora do Git | O ambiente não pode ser recriado só a partir do repositório |

Em dez/2026 a imagem passou de `python:3.9-slim` para `python:3.13-slim`, fixada por digest, com Flask 3.1.3, Werkzeug 3.1.9 e gunicorn 27.0.1. Antes da troca, entraram testes do CRUD, do 400 e do 404. Os 5 testes passaram na versão antiga (Python 3.9.25, Flask 2.2.2, Werkzeug 2.3.8, cobertura de 97%, com 22 avisos de depreciação) e na nova (Python 3.13.18, sem nenhum aviso, rodando com `-W error::DeprecationWarning`). A imagem nova subiu com o gunicorn e respondeu ao `POST` e ao `GET /tasks`.

## Do Swarm para o Kubernetes

Correspondência usada na migração para o [homelab-k8s](https://github.com/theunrealryan/homelab-k8s):

| Docker Swarm | Kubernetes |
| --- | --- |
| `service` com `replicas` | `Deployment` + `Service` |
| `deploy.labels` do Traefik | `Ingress` (Traefik como *ingress controller* do K3s) |
| *Overlay network* compartilhada | Rede do cluster (CNI) e DNS de `Service` |
| `deploy.mode: global` | `DaemonSet` |
| `placement.constraints` | `nodeSelector` e *affinity* |
| `update_config` e `--rollback` | Estratégia `RollingUpdate` e `kubectl rollout undo` |
| `healthcheck` | `livenessProbe` e `readinessProbe` |
| Docker secrets e configs | `Secret` e `ConfigMap` |
| `docker stack deploy` por SSH | `kubectl apply -k` (Kustomize) |
| `tasks.<serviço>` no `dns_sd_configs` | `ServiceMonitor` do Prometheus Operator |

## Licença

[MIT](./LICENSE)
