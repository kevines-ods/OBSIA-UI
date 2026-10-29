"""Sonde : un pont ACP respecte-t-il `session/cancel` ? (phase 29, US Stop)

Lance le pont, ouvre une session, envoie un prompt long, puis, après quelques
secondes, la notification `session/cancel`. Mesure le délai jusqu'à la réponse
du prompt et sa `stopReason` (le protocole attend `cancelled`). Coûte un début
de tour : quelques centaines de jetons.
Usage : python3 docs/mesures/sonde_annulation_acp.py <commande du pont…>
"""
import json, subprocess, sys, tempfile, threading, time

cmd = sys.argv[1:]
p = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, bufsize=1)
reponses, morceaux = {}, [0]
def lire():
    for ligne in p.stdout:
        try: m = json.loads(ligne)
        except ValueError: continue
        if "id" in m and "method" in m:  # demande de l'agent : on refuse poliment
            envoyer({"jsonrpc": "2.0", "id": m["id"], "result": {"outcome": {"outcome": "cancelled"}}} if m["method"] == "session/request_permission"
                    else {"jsonrpc": "2.0", "id": m["id"], "error": {"code": -32601, "message": "non"}})
        elif "id" in m: reponses[m["id"]] = (time.monotonic(), m)
        elif m.get("method") == "session/update": morceaux[0] += 1
def envoyer(m): p.stdin.write(json.dumps(m) + "\n"); p.stdin.flush()
def attendre(i, delai):
    fin = time.monotonic() + delai
    while i not in reponses and time.monotonic() < fin: time.sleep(.05)
    return reponses.get(i)
threading.Thread(target=lire, daemon=True).start()
envoyer({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": 1, "clientCapabilities": {}}})
assert attendre(1, 120), "pas d'initialize"
envoyer({"jsonrpc": "2.0", "id": 2, "method": "session/new", "params": {"cwd": tempfile.mkdtemp(), "mcpServers": []}})
r = attendre(2, 60); sid = r[1]["result"]["sessionId"]
envoyer({"jsonrpc": "2.0", "id": 3, "method": "session/prompt", "params": {"sessionId": sid, "prompt": [{"type": "text",
    "text": "Écris, sans outil, la liste numérotée des entiers de 1 à 2000, un par ligne, en toutes lettres."}]}})
time.sleep(8)
avant = morceaux[0]; t0 = time.monotonic()
envoyer({"jsonrpc": "2.0", "method": "session/cancel", "params": {"sessionId": sid}})
r = attendre(3, 60)
apres = morceaux[0]
print(json.dumps({"pont": " ".join(cmd), "morceaux_avant": avant, "repondu": bool(r),
                  "delai_s": round(r[0] - t0, 2) if r else None,
                  "reponse": (r[1].get("result") or r[1].get("error")) if r else None, "morceaux_apres": apres}, ensure_ascii=False))
p.kill()
