import { useEffect, useState } from "react";
import Login from "./components/Login.jsx";
import Painel from "./components/Painel.jsx";
import { getMe, logout } from "./services/api.js";
import "./style.css";

const SESSION_KEY = "bolsa_sd_sessao";

function lerSessaoSalva() {
  try {
    const raw = sessionStorage.getItem(SESSION_KEY);
    return raw ? JSON.parse(raw) : null;
  } catch {
    return null;
  }
}

export default function App() {
  const [sessao, setSessao] = useState(lerSessaoSalva);
  const [validandoSessao, setValidandoSessao] = useState(Boolean(lerSessaoSalva()));
  const [saindo, setSaindo] = useState(false);
  const [erroSaida, setErroSaida] = useState("");

  useEffect(() => {
    const salva = lerSessaoSalva();
    if (!salva?.access_token) {
      setValidandoSessao(false);
      return;
    }

    let cancelado = false;
    getMe(salva.access_token)
      .then((investidor) => {
        if (!cancelado) {
          const atualizada = { ...salva, investidor };
          sessionStorage.setItem(SESSION_KEY, JSON.stringify(atualizada));
          setSessao(atualizada);
        }
      })
      .catch((error) => {
        if (!cancelado && error.status === 401) {
          sessionStorage.removeItem(SESSION_KEY);
          setSessao(null);
        }
      })
      .finally(() => {
        if (!cancelado) setValidandoSessao(false);
      });

    return () => {
      cancelado = true;
    };
  }, []);

  function entrar(novaSessao) {
    sessionStorage.setItem(SESSION_KEY, JSON.stringify(novaSessao));
    setSessao(novaSessao);
    setErroSaida("");
  }

  async function sair() {
    if (saindo) return;
    setSaindo(true);
    setErroSaida("");

    try {
      await logout(sessao.access_token);
      sessionStorage.removeItem(SESSION_KEY);
      setSessao(null);
    } catch (error) {
      if (error.status === 401) {
        sessionStorage.removeItem(SESSION_KEY);
        setSessao(null);
      } else {
        setErroSaida("Não foi possível confirmar o encerramento da sessão no servidor.");
      }
    } finally {
      setSaindo(false);
    }
  }

  if (validandoSessao) {
    return (
      <main className="login">
        <h1>Home Broker</h1>
        <p role="status">Recuperando sessão do investidor...</p>
      </main>
    );
  }

  if (!sessao) {
    return <Login onEntrar={entrar} />;
  }

  return (
    <Painel
      sessao={sessao}
      onSair={sair}
      saindo={saindo}
      erroSaida={erroSaida}
      onSessaoExpirada={() => {
        sessionStorage.removeItem(SESSION_KEY);
        setSessao(null);
      }}
    />
  );
}
