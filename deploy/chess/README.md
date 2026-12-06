# Deploying the chess app

Stack `chess`, service `web`, container `chess-web-1`, port 8080, route name `chess` (reuse it: the VM allows 5 hostnames ever).
Follow `~/.local/share/metarein/_skills/metarein-publish/SKILL.md`. Photos live in the volume `chess_data`, which is NOT in the team's backup: a VM replacement loses it.

Every command that reads a secret runs in a subshell that starts with `set +x` (a trace would print the token, hash or password), and every curl starts with `-q` (no `.curlrc` can turn on verbose or trace output).

## Redeploy

1. Build the image from the committed tree, tagged with the short sha (never `latest`):

   ```bash
   (set +x -o pipefail; git archive --format=tar HEAD | curl -q -sS --fail-with-body -H @<(printf 'X-API-Key: %s\n' "$(kv get secrets/$METAREIN_TEAM/portainer-token)") -X POST -H 'Content-Type: application/x-tar' --data-binary @- "http://127.0.0.1:9000/api/endpoints/1/docker/build?t=chess:$(git rev-parse --short HEAD)" | jq -se 'length>0 and all(.[]; (has("error") or has("errorDetail"))|not)')
   ```

   The answer is a stream: an `error`/`errorDetail` object is a failed build even on HTTP 200. This prints `true` and exits 0 only for a clean build; otherwise do not go on.
2. Put that tag in `image:` of `compose.yml` and commit.
3. Update the stack. Its `Id` (this call prints the id only, never the stack's env, which holds the hash):

   ```bash
   (set +x; curl -q -sS --fail-with-body -H @<(printf 'X-API-Key: %s\n' "$(kv get secrets/$METAREIN_TEAM/portainer-token)") http://127.0.0.1:9000/api/stacks | jq '.[] | select(.Name=="chess") | .Id')
   ```

   The password hash is computed from the stash on stdin, lives only in an unexported variable inside the subshell (`+a` and `unset` first, so neither allexport nor an exported `HASH` hands it to child processes) and reaches `jq` on stdin (not in its environment or argv); it is never written to a file or printed. It does persist in Portainer's stack env and the container's `Config.Env`: never print either (step 4 reads named fields only). The subshell stops if the hash is empty:

   ```bash
   (set +x +a -e -o pipefail; unset HASH; HASH=$(kv get secrets/$METAREIN_TEAM/chess-app-password | python3 -m chess_app.hashpw); test -n "$HASH"; printf '%s' "${HASH//\$/\$\$}" | jq -Rs --rawfile c deploy/chess/compose.yml '{stackFileContent:$c, env:[{name:"APP_PASSWORD_HASH",value:.}], prune:true, pullImage:false}' | curl -q -sS --fail-with-body -H @<(printf 'X-API-Key: %s\n' "$(kv get secrets/$METAREIN_TEAM/portainer-token)") -X PUT -H 'Content-Type: application/json' --data-binary @- 'http://127.0.0.1:9000/api/stacks/<Id>?endpointId=1' -o /dev/null -w '%{http_code}\n')
   ```

   Compose interpolates `$` in stack env values, which cuts the hash at its first `$` and the app refuses to start ("unset or malformed"): every `$` in the value is doubled (`${HASH//\$/\$\$}`). Run it from the repo root so `chess_app` imports. The first create is the same body, `POST /api/stacks/create/standalone/string?endpointId=1` with `name:"chess"`.
4. Wait for stack `Status` 1 and container `chess-web-1` running; the route (`metarein-runner apps set chess chess-web-1:8080`) stays. The container has `mem_limit: 1g` (`HostConfig.Memory` 1073741824): recognition and the Stockfish engine share it, one at a time. Read named fields only, never the full stack JSON or a full container inspect (both carry the env):

   ```bash
   (set +x; curl -q -sS --fail-with-body -H @<(printf 'X-API-Key: %s\n' "$(kv get secrets/$METAREIN_TEAM/portainer-token)") http://127.0.0.1:9000/api/stacks | jq -c '.[] | select(.Name=="chess") | {Id, Status}'; curl -q -sS --fail-with-body -H @<(printf 'X-API-Key: %s\n' "$(kv get secrets/$METAREIN_TEAM/portainer-token)") http://127.0.0.1:9000/api/endpoints/1/docker/containers/chess-web-1/json | jq -c '{State:.State.Status, OOMKilled:.State.OOMKilled, Image:.Config.Image, Memory:.HostConfig.Memory}')
   ```

   Then check the public URL: 401 without credentials, 200 with them. Give curl the credentials only as a config on stdin, never in argv or output; the password loses trailing CR/LF only, exactly as `chess_app/hashpw.py` does:

   ```bash
   (set +x -o pipefail; kv get secrets/$METAREIN_TEAM/chess-app-password | python3 -c 'import sys, base64; p = sys.stdin.read().rstrip("\r\n"); print("header = \"Authorization: Basic %s\"" % base64.b64encode(("x:" + p).encode()).decode())' | curl -q -sS -K - -o /dev/null -w '%{http_code}\n' https://chess.<label>.<apps domain>/)
   ```

   The same `-K -` with `-X POST -H 'Content-Type: application/json' -d '{"placement":"<fen placement>","turn":"w","castling":"KQkq"}' …/api/analyze` must answer an evaluation in under 4 s.
5. Keep the previous tag as the rollback (put it back in `compose.yml`, repeat step 3). Delete test tags you built (`DELETE /api/endpoints/1/docker/images/chess:<tag>`), never the live tag in `compose.yml` nor the rollback tag, even when one of them was first built as a test: step 3 runs with `pullImage:false`, so a deleted rollback tag cannot come back.

To change the password: store a new one under `chess-app-password` through the owner's intake link, then repeat step 3.
