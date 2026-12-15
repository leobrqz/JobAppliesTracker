# JobTracker {{VERSION}} — Windows x64 portable

**Track every application, remember which resume you sent, and see who replies.**

No installation, terminal or developer tools are needed. Everything the app
needs is inside this folder. Extract it anywhere you can write to, for example
`D:\Apps\JobTracker`, and double-click `JobTracker.exe`.

## Download and run

1. Download `JobTracker-Windows-x64-{{VERSION}}.zip` from
   [Releases](https://github.com/leobrqz/JobAppliesTracker/releases/latest).
2. Extract the whole ZIP to a folder of your choice. Avoid running directly
   from inside the ZIP or from a read-only folder.
3. Double-click **JobTracker.exe**. The launcher starts the local services,
   opens JobTracker in your default browser and stays in the notification area
   (system tray) so the app keeps running.
4. Use the tray icon to reopen JobTracker, open your data folder, check for
   updates, or **Stop and exit**. Closing only the browser tab does not stop
   the local services. If `JobTracker.exe` exits, crashes or is terminated,
   Windows closes its per-instance Job Object and stops the bundled backend
   tree so no local service is left running.

Windows may show a SmartScreen prompt because the launcher is not code-signed
with a commercial certificate. The release also publishes SHA-256 hashes so
you can verify the ZIP from `SHA256SUMS.txt` or the signed
`update-manifest.json`.

Requirements: Windows 10/11 x64 and a modern browser (Chrome, Edge or Firefox).
The bundled backend and web interface run locally on loopback only.

## Your data, settings and secrets

Everything personal lives in the **`data`** folder next to `JobTracker.exe`:

| Path | Contents |
| --- | --- |
| `data/jobappliestracker.db` | SQLite database with applications, profile and history |
| `data/storage/` | Uploaded resumes, documents and attachments |
| `data/.env` | Optional configuration and AI API keys (created on first run) |
| `data/logs/` | Local diagnostic logs |
| `data/updates/` | Temporary update downloads and rollback copies |

Updates replace only `app/` and `JobTracker.exe` (plus README/license files);
they never touch `data/`. To move or back up the portable app, copy the whole
folder or use **Settings → Data & backups**. Browser interface preferences
(theme, table columns, language/date format) are stored by your browser for
the local app address.

Do not share your `data` folder or `.env` file. The app has no sign-in screen,
so keep it on loopback and avoid exposing its ports to your network.

## Update

JobTracker checks the latest **stable** release of
[leobrqz/JobAppliesTracker](https://github.com/leobrqz/JobAppliesTracker/releases)
in the background without slowing startup. Open **Settings → Updates** to see
your version. When a newer version exists, click **Update to vX.Y.Z and
restart**: the app downloads the package over HTTPS, verifies the signed
manifest, SHA-256 digest, platform and version, extracts it safely, closes,
swaps the application files with a backup, and relaunches the new version.
Your `data` folder stays in place.

- Offline or GitHub unavailable? The app keeps working; retry later.
- Verification or startup failure? The previous version is restored
  automatically and your data is untouched.
- Downgrades and same-version reinstalls are rejected.
- **Manual update:** download the new ZIP from Releases, stop JobTracker from
  the tray, extract the new ZIP, and copy your old `data` folder into the new
  folder (or replace only `app\` and `JobTracker.exe` while keeping `data`).
  You can also check the release's `SHA256SUMS.txt` before running it.

Only stable releases (`vX.Y.Z`, not drafts or prereleases) are offered.
Updates are signed with the project's release key; the matching public key is
embedded in the app. Auto-update currently supports this Windows x64 portable
package only. The app does not install a Windows service or auto-start entry.

## Limitations

- Windows x64 only for this package; macOS/Linux users can still run from
  source as described in the repository README.
- AI features are optional. Codex CLI integration needs a locally installed
  Codex login; OpenAI/Anthropic keys are configured in `data/.env` and require
  a restart of JobTracker to take effect.
- The browser extension can be paired in Settings and pointed at the API URL
  shown there; local ports are selected automatically if the defaults are busy.
- The launcher is not commercially code-signed, so SmartScreen may warn on
  first run.

## Português (Brasil)

**Baixar e usar:** baixe `JobTracker-Windows-x64-{{VERSION}}.zip` em
[Releases](https://github.com/leobrqz/JobAppliesTracker/releases/latest),
extraia para uma pasta com permissão de escrita e execute `JobTracker.exe` com
dois cliques. Não precisa instalar Python, Node nem abrir terminal. O app abre
no navegador e fica no ícone da bandeja do Windows; use o menu do ícone para
reabrir, abrir a pasta de dados, ver atualizações ou sair.

**Dados:** tudo fica em `data\` ao lado do executável
(`jobappliestracker.db`, `storage\`, `.env` e `logs\`). Atualizações trocam
apenas `app\` e `JobTracker.exe`, preservando `data\`. Configure chaves de IA
opcionais em `data\.env` e reinicie o app. Se `JobTracker.exe` for encerrado,
falhar ou for finalizado à força, o Job Object por instância do Windows é
fechado e o backend local é encerrado junto, sem deixar serviço órfão.

**Atualização:** o app verifica automaticamente releases estáveis no GitHub,
sem bloquear a inicialização. Em **Settings → Updates** aparecem a versão
atual e o botão **Update to vX.Y.Z and restart**. O pacote é baixado por HTTPS
e conferido (assinatura do manifesto, SHA-256, plataforma e versão) antes da
troca; se algo falhar, a versão anterior é restaurada. Sem internet o app
continua funcionando. Para atualizar manualmente, baixe o ZIP novo, feche o
JobTracker pela bandeja, extraia e copie sua pasta `data\` para a pasta nova.
