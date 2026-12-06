# Deploying the chess app

Stack `chess`, service `web`, container `chess-web-1`, port 8080, route name `chess` (reuse it: the VM allows 5 hostnames ever).
Follow `~/.local/share/metarein/_skills/metarein-publish/SKILL.md`. Photos live in the volume `chess_data`, which is NOT in the team's backup: a VM replacement loses it.

## Redeploy

1. Build the image from the committed tree, tagged with the short sha (never `latest`):

   ```bash
   (set -o pipefail; git archive --format=tar HEAD | curl -sS --fail-with-body -H @<(printf 'X-API-Key: %s\n' "$(kv get secrets/$METAREIN_TEAM/portainer-token)") -X POST -H 'Content-Type: application/x-tar' --data-binary @- "http://127.0.0.1:9000/api/endpoints/1/docker/build?t=chess:$(git rev-parse --short HEAD)" | jq -se 'length>0 and all(.[]; (has("error") or has("errorDetail"))|not)')
   ```

   The answer is a stream: an `error`/`errorDetail` object is a failed build even on HTTP 200. This prints `true` and exits 0 only for a clean build; otherwise do not go on.
2. Put that tag in `image:` of `compose.yml` and commit.
3. Update the stack. Its `Id` (this call prints the id only, never the stack's env, which holds the hash):

   ```bash
   curl -sS --fail-with-body -H @<(printf 'X-API-Key: %s\n' "$(kv get secrets/$METAREIN_TEAM/portainer-token)") http://127.0.0.1:9000/api/stacks | jq '.[] | select(.Name=="chess") | .Id'
   ```

   The password hash is computed from the stash on stdin and goes only into the stack env value `APP_PASSWORD_HASH`; it is never written to a file or printed. Stop if the hash is empty:

   ```bash
   HASH=$(kv get secrets/$METAREIN_TEAM/chess-app-password | python3 -m chess_app.hashpw) && test -n "$HASH" && HASH=${HASH//\$/\$\$} && HASH=$HASH jq -n --rawfile c deploy/chess/compose.yml '{stackFileContent:$c, env:[{name:"APP_PASSWORD_HASH",value:$ENV.HASH}], prune:true, pullImage:false}' | curl -sS --fail-with-body -H @<(printf 'X-API-Key: %s\n' "$(kv get secrets/$METAREIN_TEAM/portainer-token)") -X PUT -H 'Content-Type: application/json' --data-binary @- 'http://127.0.0.1:9000/api/stacks/<Id>?endpointId=1' -o /dev/null
   ```

   Compose interpolates `$` in stack env values, which cuts the hash at its first `$` and the app refuses to start ("unset or malformed"): double every `$` in the value (`HASH=${HASH//\$/\$\$}` before the `jq`). Run it from the repo root so `chess_app` imports. Check afterwards: 401 without credentials, 200 with them. Give curl the credentials only as a config on stdin, never in argv or output:

   ```bash
   printf 'header = "Authorization: Basic %s"\n' "$(kv get secrets/$METAREIN_TEAM/chess-app-password | tr -d '\r\n' | sed 's/^/x:/' | base64 -w0)" | curl -sS -K - -o /dev/null -w '%{http_code}\n' https://chess.<label>.<apps domain>/
   ```

   The same `-K -` with `-X POST -H 'Content-Type: application/json' -d '{"placement":"<fen placement>","turn":"w","castling":"KQkq"}' …/api/analyze` must answer an evaluation in under 4 s. The first create is the same body, `POST /api/stacks/create/standalone/string?endpointId=1` with `name:"chess"`.
4. Wait for stack `Status` 1 and container `chess-web-1` running; the route (`metarein-runner apps set chess chess-web-1:8080`) stays. The container has `mem_limit: 1g` (`HostConfig.Memory` 1073741824): recognition and the Stockfish engine share it, one at a time.
5. Keep the previous tag as the rollback (put it back in `compose.yml`, repeat step 3); delete any test tag you built (`DELETE /api/endpoints/1/docker/images/chess:<tag>`).

To change the password: store a new one under `chess-app-password` through the owner's intake link, then repeat step 3.
