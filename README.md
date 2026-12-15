# ARR Stack Installer

[![CI](https://github.com/devgpudi/arr-installer/actions/workflows/ci.yml/badge.svg)](https://github.com/devgpudi/arr-installer/actions/workflows/ci.yml)

Instalador em Python para montar uma stack de mídia auto-hospedada com Docker Compose. Além de gerar os containers, ele espera o primeiro boot, extrai API keys, aplica credenciais compartilhadas, conecta Prowlarr, Radarr, Sonarr, Bazarr, qBittorrent, Jellyfin, Jellyseerr e Dashy.

## Sumário

- [Serviços incluídos](#serviços-incluídos)
- [Recursos](#recursos)
- [Requisitos](#requisitos)
- [Instalação](#instalação)
- [Uso interativo](#uso-interativo)
- [Uso não interativo com YAML](#uso-não-interativo-com-yaml)
- [Dry-run e geração sem Docker](#dry-run-e-geração-sem-docker)
- [Portas e versões das imagens](#portas-e-versões-das-imagens)
- [Estrutura gerada](#estrutura-gerada)
- [Credenciais e reexecuções](#credenciais-e-reexecuções)
- [Segurança](#segurança)
- [Backup e restauração](#backup-e-restauração)
- [Atualização e migração](#atualização-e-migração)
- [Solução de problemas](#solução-de-problemas)
- [Desenvolvimento e testes](#desenvolvimento-e-testes)
- [Licença](#licença)

## Serviços incluídos

| Serviço | Função |
| --- | --- |
| **qBittorrent** | Cliente de torrent com autenticação na WebUI |
| **Prowlarr** | Gerenciador de indexadores |
| **Radarr** | Gerenciador de filmes |
| **Sonarr** | Gerenciador de séries |
| **Jellyfin** | Servidor de mídia |
| **Jellyseerr** | Solicitações de mídia integradas ao Jellyfin |
| **Bazarr** | Legendas |
| **FlareSolverr** | Apoio a indexadores protegidos por Cloudflare |
| **Dashy** | Dashboard com atalhos para todos os serviços |

## Recursos

- CLI interativa com `questionary` e `rich`
- Seleção de serviços e inclusão automática de dependências
- Detecção do IP da LAN e uso opcional de bind por IP
- Credenciais administrativas compartilhadas entre Jellyfin, Servarr, qBittorrent e download clients
- Extração automática de API keys e espera pelo primeiro boot
- Vinculação automática de Prowlarr com Sonarr/Radarr e FlareSolverr
- Criação automática das pastas raiz do Radarr/Sonarr
- Configuração automática do Bazarr e do cliente qBittorrent
- Bootstrap do Jellyseerr com Jellyfin, Radarr e Sonarr
- Geração do Dashy em YAML estruturado
- Reexecução idempotente com sincronização de credenciais
- Tabela de progresso ao vivo com spinners e atualizações thread-safe
- Healthchecks para os containers LinuxServer
- Pré-checagem de portas ocupadas antes de iniciar a stack
- Log rotativo em `arr_installer.log`, com mascaramento de senhas
- Modo não interativo por YAML, `--generate-only` e `--dry-run`
- Testes automatizados e CI no GitHub Actions (Ubuntu e Windows)

## Requisitos

- [Docker](https://docs.docker.com/get-docker/) com Docker Compose
- Daemon do Docker em execução
- [uv](https://github.com/astral-sh/uv)
- Git
- Python `>=3.12` (veja [`pyproject.toml`](pyproject.toml))

O projeto foi testado em Windows e Fedora Server.

## Instalação

```bash
git clone https://github.com/devgpudi/arr-installer.git
cd arr-installer
uv sync
```

Opcionalmente, ative o ambiente virtual:

**Linux/macOS:**

```bash
source .venv/bin/activate
```

**Windows:**

```powershell
.venv\Scripts\activate
```

## Uso interativo

```bash
uv run main.py
```

Flags disponíveis:

```bash
uv run main.py --verbose   # DEBUG no arr_installer.log
uv run main.py --debug     # idem
uv run main.py --help
```

### Fluxo interativo

- O caminho de instalação é expandido, resolvido, criado e testado para escrita.
- Você escolhe o timezone e o IPv4 usado nos links dos serviços.
- O IP local é detectado automaticamente e aparece como padrão.
- Você pode publicar as portas somente no IP escolhido.
- Selecionar `Jellyseerr` também habilita `Jellyfin`, `Radarr` e `Sonarr`.
- Selecionar `FlareSolverr` também habilita `Prowlarr`.
- O instalador pede um usuário, uma senha e um e-mail administrativos.
- As mesmas credenciais são usadas no qBittorrent e nos download clients dos serviços Arr.

### IP do servidor e bind de portas

O IP escolhido é usado nos links do Dashy, nas URLs externas do Jellyseerr, na tabela de status e no resumo final. O tráfego entre containers continua usando os nomes internos do Compose (`prowlarr`, `radarr`, `sonarr`, `jellyfin`, `qbittorrent`, `seerr`).

Com bind habilitado, o Compose publica portas como `192.168.1.10:8080:8080`. O próprio instalador também passa a usar esse IP nas chamadas de API.

> **Docker Desktop:** publicar o IP da LAN dentro da VM do Docker pode falhar com `cannot assign requested address`. Nesse caso, mantenha o bind desabilitado.

## Uso não interativo com YAML

Copie o exemplo e ajuste os valores:

```bash
cp config.example.yml install.yml
uv run main.py --config install.yml
```

Exemplo mínimo:

```yaml
install_path: /opt/server
timezone: America/Sao_Paulo
services:
  - qbittorrent
  - prowlarr
  - radarr
  - sonarr
  - jellyfin
  - jellyseerr
  - bazarr
  - flaresolverr
  - dashy
admin_user: admin
admin_pass: "troque-esta-senha"
admin_email: admin@example.com
server_ip: 192.168.1.10
bind_ip: false
```

Chaves aceitas:

| Chave | Obrigatória | Observação |
| --- | --- | --- |
| `install_path` | sim | Caminho absoluto ou relativo ao arquivo YAML |
| `timezone` | sim | Nome IANA, como `America/Sao_Paulo` |
| `services` | sim | Lista não vazia de serviços |
| `admin_user` | sim | Usuário administrativo compartilhado |
| `admin_pass` | sim | Mínimo de 8 caracteres |
| `admin_email` | não | Padrão `admin@example.com` |
| `server_ip` | não | Detectado automaticamente quando omitido |
| `bind_ip` | não | `true` exige que o IP pertença à máquina |
| `puid` / `pgid` | não | IDs usados pelas imagens LinuxServer |

No modo não interativo:

- Compose e Dashy existentes são sobrescritos, mantendo uma cópia `.bak`.
- Conflitos de porta encerram a execução com código de saída diferente de zero.
- Não há prompts; use `--dry-run` antes para revisar o Compose.

## Dry-run e geração sem Docker

```bash
# Apenas imprime o docker-compose.yml que seria gerado. Nada é escrito.
uv run main.py --config install.yml --dry-run

# Cria pastas, qBittorrent.conf, Dashy e docker-compose.yml, sem iniciar containers.
uv run main.py --config install.yml --generate-only
```

`--dry-run` e `--generate-only` são mutuamente exclusivos. Sem `--config`, o modo interativo continua sendo usado para coletar os dados, mas o dry-run não cria diretórios nem arquivos.

## Portas e versões das imagens

As imagens são fixadas em versões testadas para tornar a instalação reproduzível:

| Serviço | Imagem | Porta publicada |
| --- | --- | --- |
| qBittorrent | `lscr.io/linuxserver/qbittorrent:5.3.1` | `8080`, `6881/tcp`, `6881/udp` |
| Prowlarr | `lscr.io/linuxserver/prowlarr:3.1.0` | `9696` |
| Radarr | `lscr.io/linuxserver/radarr:7.0.3` | `7878` |
| Sonarr | `lscr.io/linuxserver/sonarr:4.0.20` | `8989` |
| Jellyfin | `lscr.io/linuxserver/jellyfin:version-12.4ubu2604` | `8096` |
| Jellyseerr | `ghcr.io/seerr-team/seerr:v3.0.1` | `5055` |
| Bazarr | `lscr.io/linuxserver/bazarr:1.6.3` | `6767` |
| FlareSolverr | `flaresolverr/flaresolverr:v3.5.2` | `8191` |
| Dashy | `lissy93/dashy:4.10.4` | `4000` |

As versões ficam centralizadas em [`config.py`](config.py), no dicionário `SERVICES`. Para atualizar, troque a tag, rode os testes e valide a stack antes de publicar.

## Estrutura gerada

```text
Server/
├── docker-compose.yml
├── config/
│   ├── qbittorrent/
│   ├── prowlarr/
│   ├── radarr/
│   ├── sonarr/
│   ├── jellyfin/
│   ├── jellyseerr/
│   ├── bazarr/
│   └── dashy/
└── data/
    ├── torrents/
    └── media/
        ├── movies/
        └── tv/
```

O `docker-compose.yml` é gerado a partir de uma estrutura Python e validado com `docker compose config` antes da inicialização. Uma versão anterior é preservada como `docker-compose.yml.bak`.

## Credenciais e reexecuções

Ao rodar novamente com as mesmas opções, o instalador sincroniza as credenciais:

- **qBittorrent:** o container é parado antes da edição para evitar que o qBittorrent sobrescreva o arquivo. O instalador atualiza `WebUI\Username` e `WebUI\Password_PBKDF2` em `config/qbittorrent/qBittorrent/qBittorrent.conf`, preservando as demais configurações.
- **Prowlarr, Radarr e Sonarr:** as credenciais de login são aplicadas novamente via API (`/api/{versão}/config/host`).
- **Download clients:** entradas existentes do qBittorrent são atualizadas via `PUT`, incluindo `username`, `password`, host, porta e categorias `tv`/`movies`.
- **Jellyseerr:** as entradas de Radarr/Sonarr são atualizadas por nome ou host/porta, sem duplicação.
- **Dashy:** o YAML é regenerado com o IP atual e uma cópia `.bak`.

Limitação conhecida: se o assistente do Jellyfin já foi concluído, o instalador não consegue trocar a senha do administrador sem a senha antiga. Se você alterou a senha fora do instalador, atualize-a na interface do Jellyfin e do Jellyseerr.

## Segurança

- A senha administrativa não é impressa no resumo e é mascarada como `***` no `arr_installer.log`.
- O arquivo `install.yml` contém a senha em texto puro. Restrinja as permissões e nunca o envie para o Git.
- O `.gitignore` bloqueia `.env`, `config/`, `data/`, `docker-compose.yml` e logs.
- O qBittorrent usa `HostHeaderValidation=true`, `CSRFProtection=true`, `LocalHostAuth=true` e `AuthSubnetWhitelistEnabled=false`.
- O Jellyseerr roda com `no-new-privileges:true` e `cap_drop: ALL`.
- O bind por IP limita a exposição das portas à interface escolhida.
- O instalador verifica o daemon com `docker info` antes de começar.
- Conflitos de porta são detectados antes do `docker compose up`; containers da própria stack são ignorados.

## Backup e restauração

### O que backupar

Backupe o diretório de instalação completo. No mínimo:

- `docker-compose.yml`
- `config/` (estado, API keys, bancos e integrações)
- `data/` (downloads e mídia, se estiverem nesse diretório)

Não é necessário backupar `.venv/`, `.uv-cache/`, `__pycache__/`, `arr_installer.log` ou caches.

### Procedimento recomendado

1. Pare a stack:

   ```bash
   docker compose down
   ```

2. Copie o diretório.

   **Windows:**

   ```powershell
   robocopy C:\Server D:\Backups\Server /MIR
   ```

   **Linux:**

   ```bash
   rsync -a /opt/server/ /backup/server/
   ```

3. Se necessário, suba novamente:

   ```bash
   docker compose up -d
   ```

### Restaurar em outro servidor

1. Instale Docker e Docker Compose.
2. Copie o diretório de instalação para o novo servidor.
3. Entre no diretório e execute `docker compose up -d`.

O instalador só é necessário se você quiser regenerar ou reconfigurar a stack.

## Atualização e migração

### Atualizar imagens

As tags estão fixadas. Para atualizar:

1. Edite as imagens em `config.py`.
2. Rode `uv run pytest -q` e `uv run ruff check .`.
3. Gere novamente com `uv run main.py --config install.yml` ou edite o Compose.
4. Valide com `docker compose config` e suba com `docker compose up -d`.

### Migrar para outro IP

Revise:

- `config/dashy/conf.yml` (atalhos usam o IP escolhido)
- Configurações do Jellyseerr (URLs externas)
- Bookmarks, proxy reverso e firewall fora deste repositório

Os links internos entre containers continuam funcionando enquanto os nomes de serviço do Compose forem mantidos.

## Solução de problemas

- **Docker não encontrado:** confirme `docker --version` e se o Docker está no `PATH`.
- **Daemon parado:** abra o Docker Desktop ou inicie o serviço e confirme com `docker info`.
- **Porta ocupada:** o instalador lista os containers que publicam a porta. Pare o conflito ou altere o IP/bind.
- **Bind falha no Docker Desktop:** rode novamente com `bind_ip: false`.
- **`uv sync` falha:** confirme Python `>=3.12`.
- **Falha de API ou boot:** consulte `arr_installer.log`; a senha é mascarada.
- **Jellyseerr com dados antigos:** atualize as configurações na interface ou restaure o backup.
- **Windows e SQLite:** pare a stack antes de backups e evite editar arquivos com os containers rodando.
- **qBittorrent com senha antiga:** confirme que a reexecução terminou sem erros; o container precisa ser parado para a edição do `.conf`.

## Desenvolvimento e testes

```bash
uv sync
uv run pytest -q
uv run ruff check .
uv run python -m compileall -q main.py api.py config.py docker.py input.py models.py status.py ui.py utils.py services tests
```

O CI executa os mesmos passos em Ubuntu e Windows. Os testes cobrem:

- geração e validação do Compose
- imagens fixadas e healthchecks
- metadados centralizados e URLs internas
- atualização de credenciais do qBittorrent
- atualização de download clients e credenciais Servarr com mocks
- configuração não interativa e dry-run
- geração do Dashy
- conflitos de porta
- mascaramento de segredos em logs

## Licença

MIT. Veja [`LICENSE`](LICENSE).
