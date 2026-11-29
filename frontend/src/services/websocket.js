export function criarConexaoWebSocket(token) {
  const apiBase = (import.meta.env.VITE_API_BASE_URL || "").replace(/\/$/, "");
  let wsUrl;

  if (apiBase && apiBase.startsWith("http")) {
    wsUrl = new URL(`${apiBase}/ws`);
  } else {
    wsUrl = new URL("/ws", window.location.origin);
  }

  wsUrl.protocol = wsUrl.protocol === "https:" ? "wss:" : "ws:";
  if (token) {
    wsUrl.searchParams.set("token", token);
  }

  return new WebSocket(wsUrl);
}
