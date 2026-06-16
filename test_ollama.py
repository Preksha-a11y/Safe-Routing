"""Quick Ollama diagnostic -- run this before llm_consumer.py"""
import urllib.request
import json
import os

OLLAMA_URL   = "http://localhost:11434"
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "gemma2:9b")

print(f"Testing Ollama at {OLLAMA_URL}")
print(f"Model: {OLLAMA_MODEL}")
print()

# Test 1: Is server reachable?
try:
    r = urllib.request.urlopen(f"{OLLAMA_URL}/api/tags", timeout=5)
    data = json.loads(r.read())
    models = [m["name"] for m in data.get("models", [])]
    print(f"[PASS] Server reachable. Installed models: {models}")
except Exception as e:
    print(f"[FAIL] Server not reachable: {e}")
    exit(1)

# Test 2: Is model in the list?
if OLLAMA_MODEL in models:
    print(f"[PASS] Model '{OLLAMA_MODEL}' is installed")
else:
    print(f"[FAIL] Model '{OLLAMA_MODEL}' NOT found. Installed: {models}")
    exit(1)

# Test 3: What is currently loaded in VRAM?
try:
    r = urllib.request.urlopen(f"{OLLAMA_URL}/api/ps", timeout=5)
    ps_data = json.loads(r.read())
    running = ps_data.get("models", [])
    if running:
        print(f"[INFO] Currently in VRAM: {[m['name'] for m in running]}")
    else:
        print(f"[INFO] Nothing currently loaded in VRAM")
except Exception as e:
    print(f"[INFO] Could not check VRAM usage: {e}")

# Test 4: Send a real inference request (120s timeout)
print(f"\nSending test inference to {OLLAMA_MODEL} (wait up to 120s)...")
payload = json.dumps({
    "model":  OLLAMA_MODEL,
    "prompt": "Reply with the single word: ready",
    "stream": False,
    "options": {"num_predict": 5, "temperature": 0.0}
}).encode("utf-8")

try:
    req = urllib.request.Request(
        f"{OLLAMA_URL}/api/generate",
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST"
    )
    with urllib.request.urlopen(req, timeout=120) as resp:
        result = json.loads(resp.read())
        response_text = result.get("response", "").strip()
        print(f"[PASS] Model responded: '{response_text}'")
        print(f"       eval_duration: {result.get('eval_duration', 0)/1e9:.1f}s")
except Exception as e:
    print(f"[FAIL] Inference failed: {e}")
    exit(1)

print("\nAll tests passed. Ollama is working correctly.")
print(f"Run: $env:OLLAMA_MODEL=\"{OLLAMA_MODEL}\" then python src/llm_consumer.py")
