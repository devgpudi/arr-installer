# ARR Stack Installer

[![CI](https://github.com/devgpudi/arr-installer/actions/workflows/ci.yml/badge.svg)](https://github.com/devgpudi/arr-installer/actions/workflows/ci.yml)

Instalador em Python para montar uma stack de mídia auto-hospedada com Docker Compose. Além de gerar os containers, ele espera o primeiro boot, extrai API keys, aplica credenciais compartilhadas, conecta Prowlarr, Radarr, Sonarr, Bazarr, qBittorrent, Jellyfin, Jellyseerr e Dashy. O Jackett é opcional e pode ser instalado como proxy Torznab ao lado do Prowlarr. O feed de atualizações com Diun + ntfy também é opcional e aparece no Dashy.

## Sumário

- [Serviços incluídos](#serviços-incluídos)
- [Recursos](#recursos)
- [Requisitos](#requisitos)
- [Instalação](#instalação)
- [Uso interativo](#uso-interativo)
- [Dashboard Dashy](#dashboard-dashy)
- [Jackett (opcional)](#jackett-opcional)
- [Atualizações com Diun + ntfy (opcional)](#atualizações-com-diun--ntfy-opcional)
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
| **Jackett** | Proxy de indexadores Torznab opcional (desmarcado por padrão) |
| **Radarr** | Gerenciador de filmes |
| **Sonarr** | Gerenciador de séries |
| **Jellyfin** | Servidor de mídia |
| **Jellyseerr** | Solicitações de mídia integradas ao Jellyfin |
| **Bazarr** | Legendas |
| **FlareSolverr** | Apoio a indexadores protegidos por Cloudflare |
| **Dashy** | Dashboard moderno com atalhos, busca e widgets nativos |
| **Atualizações** | Feed opcional de novas versões de imagens com Diun + ntfy |

## Recursos

- CLI interativa com `questionary` e `rich`
- Seleção de serviços e inclusão automática de dependências
- Detecção do IP da LAN e uso opcional de bind por IP
- Credenciais administrativas compartilhadas entre Jellyfin, Servarr, qBittorrent e download clients
- Extração automática de API keys e espera pelo primeiro boot
- Vinculação automática de Prowlarr com Sonarr/Radarr e FlareSolverr
- Jackett opcional, com configuração persistente e integração manual via Torznab
- Feed opcional de atualizações com Diun + ntfy, exibido no Dashy, sem atualização automática
- Criação automática das pastas raiz do Radarr/Sonarr
- Configuração automática do Bazarr e do cliente qBittorrent
- Bootstrap do Jellyseerr com Jellyfin, Radarr e Sonarr
- Dashy com tema Catppuccin, layout masonry, seções agrupadas e widgets de relógio, clima e busca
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
- O `Jackett` é opcional e aparece desmarcado por padrão; ele não força a instalação do Prowlarr.
- **Atualizações** é opcional e aparece desmarcado por padrão; selecioná-lo instala Diun + ntfy.
- Se `Dashy` estiver selecionado, você pode informar cidade e chave do OpenWeatherMap para habilitar o widget de clima (opcional).
- O instalador pede um usuário, uma senha e um e-mail administrativos.
- As mesmas credenciais são usadas no qBittorrent e nos download clients dos serviços Arr.

### IP do servidor e bind de portas

O IP escolhido é usado nos links do Dashy, nas URLs externas do Jellyseerr, na tabela de status e no resumo final. O tráfego entre containers continua usando os nomes internos do Compose (`prowlarr`, `jackett`, `radarr`, `sonarr`, `jellyfin`, `qbittorrent`, `seerr`, `ntfy`).

Com bind habilitado, o Compose publica portas como `192.168.1.10:8080:8080`. O próprio instalador também passa a usar esse IP nas chamadas de API.

> **Docker Desktop:** publicar o IP da LAN dentro da VM do Docker pode falhar com `cannot assign requested address`. Nesse caso, mantenha o bind desabilitado.

## Dashboard Dashy

O `conf.yml` gerado usa:

- Tema `catppuccin`, layout `masonry` e interface em português (`pt`).
- Seções agrupadas: **Visão geral**, **Mídia**, **Downloads** e **Ferramentas** (somente categorias com serviços selecionados são criadas).
- Widget nativo de **relógio** no timezone configurado no instalador, com formato `pt-BR`.
- Widget nativo de **busca** com DuckDuckGo, Google e YouTube, além da busca global do Dashy (`Enter` pesquisa no DuckDuckGo; bangs como `/g` e `/y` continuam disponíveis).
- Widget nativo de **clima** via OpenWeatherMap quando `weather_city` e `weather_api_key` são informados.

Quando o Jackett é selecionado, ele aparece na seção **Downloads** junto com Prowlarr, qBittorrent e FlareSolverr.

Quando **Atualizações** é selecionado, o Dashy ganha uma seção **Atualizações** com o widget nativo `ntfy-stream`, alimentado pelo tópico `arr-updates` do ntfy local, além de um atalho para o feed. O widget exibe em tempo real as notificações recebidas enquanto o dashboard está aberto; o atalho (ou `http://<IP-do-servidor>:8090/arr-updates`) abre o feed completo do ntfy com o histórico em cache.

O widget de clima precisa de uma chave gratuita do [OpenWeatherMap](https://openweathermap.org/api). Sem cidade e chave, o widget é omitido e o restante do dashboard funciona normalmente.

A chave não é gravada no `conf.yml`: o arquivo referencia a variável `DASHY_WEATHER_API_KEY`, que o Dashy resolve no servidor via proxy. A chave fica no `docker-compose.yml` como variável de ambiente do container e no `install.yml`, portanto restrinja as permissões desses arquivos.

## Jackett (opcional)

O Jackett é um proxy de indexadores Torznab e pode ser instalado junto com o Prowlarr. Ele vem desmarcado no modo interativo e não faz parte da seleção padrão do exemplo YAML. O Prowlarr continua sendo o ponto central de sincronização; o Jackett entra como uma fonte Torznab adicional.

- No modo interativo, marque **Jackett** na lista de serviços.
- No modo YAML, adicione `- jackett` à lista `services`.
- Acesse `http://<IP-do-servidor>:9117` e cadastre seus trackers no Jackett.
- Para integrar ao Prowlarr, adicione cada indexer do Jackett como **Generic Torznab** no Prowlarr. Use a URL interna `http://jackett:9117/api/v2.0/indexers/<indexer>/results/torznab` com API path `/api` e a API key exibida no Jackett. O Prowlarr sincroniza os indexers com Radarr/Sonarr.
- Sem Prowlarr, a mesma URL Torznab pode ser adicionada diretamente em Radarr/Sonarr.
- O instalador não cadastra trackers no Jackett automaticamente, porque cada tracker exige credenciais e escolhas próprias.
- O instalador monta apenas `/config`; o diretório `/downloads` (blackhole) é opcional e pode ser adicionado manualmente ao Compose.
- Defina uma senha de administrador no Jackett antes de expor a porta `9117` fora da LAN.

## Atualizações com Diun + ntfy (opcional)

Esse recurso adiciona um feed de notificações de novas versões de imagens, **sem atualizar nada automaticamente**.

- No modo interativo, marque **Atualizações** na lista de serviços.
- No modo YAML, adicione `- ntfy` à lista `services`; o Diun é incluído automaticamente.
- O **Diun** monitora as imagens dos serviços selecionados a cada 6 horas, usando o provider de arquivo (`config/diun/images.yml`). Ele **não monta o `docker.sock`**.
- Quando encontra uma tag mais recente, o Diun publica uma notificação no **ntfy** local, no tópico `arr-updates`.
- O ntfy fica disponível em `http://<IP-do-servidor>:8090/arr-updates` e o Dashy exibe o feed na seção **Atualizações** com o widget `ntfy-stream`.
- O widget `ntfy-stream` mostra em tempo real as notificações recebidas enquanto o dashboard está aberto. Para consultar avisos anteriores, abra o atalho **Atualizações** ou acesse `http://<IP-do-servidor>:8090/arr-updates`.
- A primeira verificação não dispara notificações em massa (`firstCheckNotif: false`). Depois disso, novas tags e mudanças de digest são notificadas.
- O Diun não altera tags, não faz pull e não reinicia containers. Para atualizar, use o feed para descobrir a versão, edite `config.py`, rode os testes e regenere/suba a stack conforme a seção de atualização.
- Imagens usadas: `binwiederhier/ntfy:v2.38.4` e `crazymax/diun:4.34.0`.
- Estado persistente: `config/ntfy` (cache de mensagens) e `config/diun` (banco do Diun, `diun.yml` e `images.yml`).
- O `images.yml` é regenerado pelo instalador. Se você adicionar um serviço manualmente, rode o instalador novamente ou edite a lista.
- Tags semver são monitoradas em modo `semver`; o Jellyfin usa modo `all` com filtro `^version-` porque a tag dele não segue semver.
- O ntfy não tem autenticação por padrão. Use somente na LAN, prefira `bind_ip: true` quando possível e não exponha a porta `8090` diretamente à internet.
- Para testar a notificação manualmente, rode `docker compose exec diun diun notif test` e acompanhe `docker compose logs -f diun`.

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
  # - jackett  # opcional: proxy de indexadores Torznab
  - radarr
  - sonarr
  - jellyfin
  - jellyseerr
  - bazarr
  - flaresolverr
  - dashy
  # - ntfy  # opcional: feed de atualizações (Diun + ntfy)
admin_user: admin
admin_pass: "troque-esta-senha"
admin_email: admin@example.com
server_ip: 192.168.1.10
bind_ip: false
# Opcional: widget de clima nativo do Dashy (OpenWeatherMap)
# weather_city: "Sao Paulo"
# weather_api_key: "sua-chave-openweathermap"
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
| `weather_city` | não | Cidade do widget de clima do Dashy; deve ser usada junto com `weather_api_key` |
| `weather_api_key` | não | Chave gratuita do OpenWeatherMap; usada via proxy do Dashy |

No modo não interativo:

- Compose e Dashy existentes são sobrescritos, mantendo uma cópia `.bak`.
- Conflitos de porta encerram a execução com código de saída diferente de zero.
- Não há prompts; use `--dry-run` antes para revisar o Compose.

## Dry-run e geração sem Docker

```bash
# Apenas imprime o docker-compose.yml que seria gerado. Nada é escrito.
uv run main.py --config install.yml --dry-run

# Cria pastas, qBittorrent.conf, Dashy, configuração do Diun e docker-compose.yml, sem iniciar containers.
uv run main.py --config install.yml --generate-only
```

`--dry-run` e `--generate-only` são mutuamente exclusivos. Sem `--config`, o modo interativo continua sendo usado para coletar os dados, mas o dry-run não cria diretórios nem arquivos.

## Portas e versões das imagens

As imagens são fixadas em versões testadas para tornar a instalação reproduzível:

| Serviço | Imagem | Porta publicada (host) |
| --- | --- | --- |
| qBittorrent | `lscr.io/linuxserver/qbittorrent:5.3.1` | `8080`, `6881/tcp`, `6881/udp` |
| Prowlarr | `lscr.io/linuxserver/prowlarr:3.1.0` | `9696` |
| Jackett | `lscr.io/linuxserver/jackett:0.25.164` | `9117` |
| Radarr | `lscr.io/linuxserver/radarr:7.0.3` | `7878` |
| Sonarr | `lscr.io/linuxserver/sonarr:4.0.20` | `8989` |
| Jellyfin | `lscr.io/linuxserver/jellyfin:version-12.4ubu2604` | `8096` |
| Jellyseerr | `ghcr.io/seerr-team/seerr:v3.0.1` | `5055` |
| Bazarr | `lscr.io/linuxserver/bazarr:1.6.3` | `6767` |
| FlareSolverr | `flaresolverr/flaresolverr:v3.5.2` | `8191` |
| Dashy | `lissy93/dashy:4.10.4` | `4000` → `8080` (container) |
| Atualizações (ntfy) | `binwiederhier/ntfy:v2.38.4` | `8090` → `80` (container) |
| Atualizações (Diun) | `crazymax/diun:4.34.0` | interno, sem porta publicada |

O Dashy escuta em `8080` dentro do container. O Compose publica essa porta como `4000` no host (`4000:8080`), então o dashboard continua acessível em `http://<IP-do-servidor>:4000`.

O Jackett é iniciado com `AUTO_UPDATE=false` para manter a versão da imagem fixada.

O feed de atualizações só é criado quando **Atualizações** (`ntfy`) é selecionado. O Diun roda sem porta publicada; apenas o ntfy expõe `8090`.

As versões ficam centralizadas em [`config.py`](config.py), no dicionário `SERVICES`. Para atualizar, troque a tag, rode os testes e valide a stack antes de publicar.

## Estrutura gerada

```text
Server/
├── docker-compose.yml
├── config/
│   ├── qbittorrent/
│   ├── prowlarr/
│   ├── jackett/
│   ├── radarr/
│   ├── sonarr/
│   ├── jellyfin/
│   ├── jellyseerr/
│   ├── bazarr/
│   ├── dashy/
│   ├── ntfy/
│   └── diun/
│       ├── diun.yml
│       └── images.yml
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
- **Jackett:** o estado fica em `config/jackett`; o instalador não altera trackers nem a API key. O container usa `AUTO_UPDATE=false` para respeitar a versão fixada.
- **Atualizações:** `config/diun/diun.yml` e `config/diun/images.yml` são regenerados com os serviços selecionados; o cache do ntfy e o banco do Diun são preservados em `config/ntfy` e `config/diun`.
- **Dashy:** o YAML é regenerado com o IP atual, tema Catppuccin, seções agrupadas e widgets nativos (relógio, clima, busca e feed de atualizações), mantendo uma cópia `.bak`.

Limitação conhecida: se o assistente do Jellyfin já foi concluído, o instalador não consegue trocar a senha do administrador sem a senha antiga. Se você alterou a senha fora do instalador, atualize-a na interface do Jellyfin e do Jellyseerr.

## Segurança

- A senha administrativa e a chave de clima não são impressas no resumo e são mascaradas como `***` no `arr_installer.log`.
- O arquivo `install.yml` contém a senha e, se configurada, a chave de clima em texto puro. Restrinja as permissões e nunca o envie para o Git.
- A chave do OpenWeatherMap fica no `docker-compose.yml` como `DASHY_WEATHER_API_KEY`; o `conf.yml` contém apenas o nome da variável, resolvida pelo proxy do Dashy no servidor.
- O `.gitignore` bloqueia `.env`, `config/`, `data/`, `docker-compose.yml` e logs.
- O qBittorrent usa `HostHeaderValidation=true`, `CSRFProtection=true`, `LocalHostAuth=true` e `AuthSubnetWhitelistEnabled=false`.
- O Jellyseerr roda com `no-new-privileges:true` e `cap_drop: ALL`.
- O Jackett não define senha de administrador por padrão; configure uma na UI antes de expor a porta `9117` fora da LAN.
- O Diun usa o provider de arquivo e não recebe acesso ao socket do Docker.
- O ntfy não tem autenticação por padrão e o tópico `arr-updates` é aberto a quem alcançar a porta `8090`; mantenha o acesso restrito à LAN.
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

As tags estão fixadas. O Diun apenas avisa quando há versão nova; ele não atualiza. Para atualizar:

1. Consulte o feed de atualizações no Dashy ou o tópico `arr-updates` no ntfy.
2. Edite as imagens em `config.py`.
3. Rode `uv run pytest -q` e `uv run ruff check .`.
4. Gere novamente com `uv run main.py --config install.yml` ou edite o Compose.
5. Valide com `docker compose config` e suba com `docker compose up -d`.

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
- **Jackett não aparece no Dashy:** selecione o Jackett na instalação e regenere o Compose/Dashy.
- **Jackett sem resultados no Prowlarr:** cadastre trackers no Jackett e adicione cada feed Torznab como **Generic Torznab** no Prowlarr, usando o host interno `jackett:9117`.
- **Widget de atualizações vazio:** o widget `ntfy-stream` só exibe mensagens recebidas a partir da conexão; o atalho **Atualizações** mostra o histórico do tópico. Confira também `docker compose logs diun` e `docker compose logs ntfy`; a primeira verificação não notifica e a próxima execução ocorre conforme o agendamento de 6 horas.
- **Nenhuma notificação de nova versão:** confirme se a imagem está em `config/diun/images.yml`, se a tag segue o padrão monitorado e se o registry está acessível. Você pode testar com `docker compose exec diun diun notif test` e listar o banco com `docker compose exec diun diun image list`.
- **ntfy inacessível:** valide `http://<IP-do-servidor>:8090/v1/health` e se a porta `8090` não está ocupada.
- **Widget de clima ausente no Dashy:** informe `weather_city` e `weather_api_key` juntos e rode o instalador novamente; a chave pode ser validada em OpenWeatherMap.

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
- geração, layout, agrupamento e widgets do Dashy
- Jackett opcional no Compose, no Dashy e na tabela de status
- feed de atualizações Diun + ntfy no Compose, na configuração gerada e no Dashy
- conflitos de porta
- mascaramento de segredos em logs

## Licença

MIT. Veja [`LICENSE`](LICENSE).
