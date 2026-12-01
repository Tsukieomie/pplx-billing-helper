# Remote MCP: Perplexity credits from your iPhone

Chain: Perplexity (iPhone/web) -> HTTPS tunnel -> `mcp_server.py` on your Mac
(127.0.0.1:8765/mcp) -> `check_credits.py` -> your Chrome session cookie (rookiepy).

## 1. Install (Mac)
```sh
cd ~/pplx-billing-helper && git checkout remote-mcp
./deploy/install.sh
```
Chrome must be signed in to perplexity.ai. The first read triggers a macOS
Keychain prompt for "Chrome Safe Storage": choose **Always Allow**, or the
launchd job will hang on the prompt.

Test locally:
```sh
python check_credits.py
TOKEN=$(security find-generic-password -a pplx -s pplx-mcp-token -w)
curl -i -H "Authorization: Bearer $TOKEN" http://127.0.0.1:8765/mcp   # not 401
```

## 2. Tunnel (named tunnel; stable URL, needs a domain on Cloudflare)
```sh
brew install cloudflared
cloudflared tunnel login
cloudflared tunnel create pplx-mcp
cloudflared tunnel route dns pplx-mcp pplx-mcp.yourdomain.com
cp deploy/cloudflared.example.yml ~/.cloudflared/pplx-mcp.yml   # edit UUID + hostname
sed "s|__HOME__|$HOME|g" deploy/com.pplx.cloudflared.plist > ~/Library/LaunchAgents/com.pplx.cloudflared.plist
launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/com.pplx.cloudflared.plist
```
No domain: `cloudflared tunnel --url http://127.0.0.1:8765` gives a throwaway
trycloudflare.com URL that changes on every restart (fine for testing).

## 3. Register in Perplexity
Account settings -> Connectors -> + Custom connector -> Remote:
- URL: `https://pplx-mcp.yourdomain.com/mcp`
- Authentication: API key / Bearer, value = the Keychain token
  (`security find-generic-password -a pplx -s pplx-mcp-token -w`)
- Transport: HTTP

Then ask: "use pplx-billing get_credits".

## Safety notes
- Anyone with the URL AND token can read your balance, nothing else. The tool is
  read-only and never returns the cookie. Rotate the token by re-running
  `security add-generic-password -U ...` and restarting the agent.
- Keep the server bound to 127.0.0.1; don't expose it without the token.
- The `/rest/billing/credits` endpoint is unofficial and may change. The
  official alternative is Perplexity's Computer MCP `usage_get` tool.
