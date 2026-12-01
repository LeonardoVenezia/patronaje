"use client";

import { useEffect, useRef, useState } from "react";
import {
  LANGUAGES,
  analyzeImage,
  crearProyecto,
  deshacerProyecto,
  enviarMensaje,
  fotoUrl,
  mensajesProyecto,
  pdfUrl,
  rehacerProyecto,
  subirFotos,
  verProyecto,
  vistaUrl,
  type GarmentSpec,
  type Mensaje,
  type Proyecto,
} from "@/lib/api";

const KEY = "taller:proyecto";

function primerMensaje(spec: GarmentSpec): string {
  const visto = [spec.categoria, spec.tecnica, spec.construccion, spec.escote]
    .filter(Boolean)
    .join(", ");
  const dudas = spec.incertidumbres.length
    ? `\n\nNo estoy segura de: ${spec.incertidumbres.join("; ")}.`
    : "";
  return (
    `Esto es lo que vi: ${visto}.${dudas}\n\n` +
    "Armé el patrón con el talle M, hilo DK y la muestra de referencia, y puse tus fotos en la portada. " +
    "Revisá la vista previa y decime qué cambiar: tu talle, el hilo, el estilo, " +
    "qué secciones mostrar, cómo explicar el texto, la portada (fondo desenfocado, tipografía del título, fotos)…"
  );
}

export default function Taller() {
  const [proyecto, setProyecto] = useState<Proyecto | null>(null);
  const [mensajes, setMensajes] = useState<Mensaje[]>([]);
  const [texto, setTexto] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [tab, setTab] = useState<"chat" | "vista">("chat");
  const [dl, setDl] = useState({ lang: "es", talles: "todos", modo: "uno", papel: "A4" });
  const fin = useRef<HTMLDivElement>(null);

  useEffect(() => {
    let id: string | null = null;
    try {
      id = localStorage.getItem(KEY);
    } catch {}
    if (!id) return;
    Promise.all([verProyecto(id), mensajesProyecto(id)])
      .then(([p, m]) => {
        setProyecto(p);
        setMensajes(m);
      })
      .catch(() => {
        try {
          localStorage.removeItem(KEY);
        } catch {}
      });
  }, []);

  useEffect(() => {
    fin.current?.scrollIntoView({ block: "end" });
  }, [mensajes, busy]);

  async function run(job: () => Promise<void>) {
    setBusy(true);
    setError("");
    try {
      await job();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Algo salió mal");
    } finally {
      setBusy(false);
    }
  }

  const subir = (files: FileList | null) =>
    files?.length &&
    run(async () => {
      const analysis = await analyzeImage(Array.from(files));
      const p = await crearProyecto(analysis.spec, analysis.image_ids ?? [analysis.image_id]);
      try {
        localStorage.setItem(KEY, p.id);
      } catch {}
      setProyecto(p);
      setMensajes([{ rol: "asistente", texto: primerMensaje(analysis.spec) }]);
    });

  const enviar = () => {
    const t = texto.trim();
    if (!t || !proyecto) return;
    setTexto("");
    setMensajes((m) => [...m, { rol: "persona", texto: t }]);
    return run(async () => {
      const p = await enviarMensaje(proyecto.id, t);
      setProyecto(p);
      setMensajes((m) => [...m, { rol: "asistente", texto: p.respuesta?.mensaje ?? "" }]);
    });
  };

  const adjuntar = (files: FileList | null) =>
    proyecto &&
    files?.length &&
    run(async () => {
      const p = await subirFotos(proyecto.id, Array.from(files));
      const nuevas = p.fotos.filter((f) => !proyecto.fotos.includes(f));
      setProyecto(p);
      setMensajes((m) => [
        ...m,
        { rol: "asistente", texto: `Sumé ${nuevas.join(", ")}. Decime dónde la querés.` },
      ]);
    });

  const mover = (f: typeof deshacerProyecto) =>
    proyecto && run(async () => setProyecto(await f(proyecto.id)));

  const nuevo = () => {
    try {
      localStorage.removeItem(KEY);
    } catch {}
    setProyecto(null);
    setMensajes([]);
  };

  if (!proyecto)
    return (
      <main className="mx-auto flex min-h-screen max-w-xl flex-col justify-center gap-4 p-4">
        <h1 className="text-2xl font-semibold">Tejedora</h1>
        <p>Subí una o más fotos de la prenda y armo el patrón. Después lo ajustamos charlando.</p>
        <label className="cursor-pointer rounded-lg bg-sage px-4 py-3 text-center font-medium text-white focus-within:ring-2">
          {busy ? "Mirando las fotos…" : "Elegir fotos"}
          <input
            type="file"
            accept="image/*"
            multiple
            className="sr-only"
            disabled={busy}
            onChange={(e) => subir(e.target.files)}
          />
        </label>
        {error && <p role="alert" className="text-clay">{error}</p>}
      </main>
    );

  const btn = "rounded-lg border border-sage px-3 py-2 disabled:opacity-40";
  return (
    <main className="flex h-screen flex-col">
      <header className="flex items-center gap-2 border-b border-sage/30 p-2">
        <h1 className="flex-1 truncate font-semibold">{proyecto.titulo}</h1>
        <button className={btn} disabled={busy || !proyecto.puede_deshacer} onClick={() => mover(deshacerProyecto)}>
          Deshacer
        </button>
        <button className={btn} disabled={busy || !proyecto.puede_rehacer} onClick={() => mover(rehacerProyecto)}>
          Rehacer
        </button>
        <button className={btn} onClick={nuevo}>Nuevo</button>
      </header>

      <div role="tablist" className="flex border-b border-sage/30 md:hidden">
        {(["chat", "vista"] as const).map((t) => (
          <button
            key={t}
            role="tab"
            aria-selected={tab === t}
            className={`flex-1 p-2 ${tab === t ? "border-b-2 border-sage font-semibold" : ""}`}
            onClick={() => setTab(t)}
          >
            {t === "chat" ? "Chat" : "Vista previa"}
          </button>
        ))}
      </div>

      <div className="grid min-h-0 flex-1 md:grid-cols-[minmax(0,2fr)_minmax(0,3fr)]">
        <section className={`${tab === "chat" ? "flex" : "hidden"} min-h-0 flex-col md:flex`}>
          <div className="flex-1 space-y-3 overflow-y-auto p-3" aria-live="polite">
            {mensajes.map((m, i) => (
              <p
                key={i}
                className={`whitespace-pre-wrap rounded-lg p-3 ${
                  m.rol === "persona" ? "ml-8 bg-sage/15" : "mr-8 bg-white"
                }`}
              >
                {m.texto}
              </p>
            ))}
            {busy && <p className="text-sage">Trabajando…</p>}
            {error && <p role="alert" className="text-clay">{error}</p>}
            <div ref={fin} />
          </div>
          <div className="flex items-center gap-2 overflow-x-auto border-t border-sage/30 p-2">
            {proyecto.fotos.map((f) => (
              <figure key={f} className="shrink-0 text-center text-xs">
                {/* eslint-disable-next-line @next/next/no-img-element */}
                <img src={fotoUrl(proyecto.id, f)} alt={f} className="h-12 w-12 rounded object-cover" />
                {f}
              </figure>
            ))}
            <label className="shrink-0 cursor-pointer rounded-lg border border-sage px-3 py-2 text-sm">
              Adjuntar foto
              <input
                type="file"
                accept="image/*"
                multiple
                className="sr-only"
                disabled={busy || proyecto.fotos.length >= 8}
                onChange={(e) => {
                  adjuntar(e.target.files);
                  e.target.value = "";
                }}
              />
            </label>
          </div>
          <form
            className="flex gap-2 border-t border-sage/30 p-2"
            onSubmit={(e) => {
              e.preventDefault();
              enviar();
            }}
          >
            <input
              className="min-w-0 flex-1 rounded-lg border border-sage/50 p-2"
              aria-label="Tu mensaje"
              placeholder="Ej.: mostrame solo el talle L"
              value={texto}
              maxLength={2000}
              onChange={(e) => setTexto(e.target.value)}
            />
            <button className="rounded-lg bg-sage px-4 text-white disabled:opacity-40" disabled={busy || !texto.trim()}>
              Enviar
            </button>
          </form>
        </section>

        <section className={`${tab === "vista" ? "flex" : "hidden"} min-h-0 flex-col border-l border-sage/30 md:flex`}>
          <iframe
            title="Vista previa del patrón"
            className="min-h-0 flex-1 bg-white"
            src={vistaUrl(proyecto.id, proyecto.version)}
          />
          <details className="border-t border-sage/30 p-2">
            <summary className="cursor-pointer font-medium">Descargar</summary>
            <div className="mt-2 grid grid-cols-2 gap-2">
              <label>
                Idioma
                <select className="w-full rounded border p-1" value={dl.lang} onChange={(e) => setDl({ ...dl, lang: e.target.value })}>
                  {LANGUAGES.map(([c, n]) => (
                    <option key={c} value={c}>{n}</option>
                  ))}
                </select>
              </label>
              <label>
                Papel
                <select className="w-full rounded border p-1" value={dl.papel} onChange={(e) => setDl({ ...dl, papel: e.target.value })}>
                  <option>A4</option>
                  <option>Letter</option>
                </select>
              </label>
              <label>
                Talles
                <select className="w-full rounded border p-1" value={dl.talles} onChange={(e) => setDl({ ...dl, talles: e.target.value })}>
                  <option value="todos">Todos</option>
                  {proyecto.talles.map((t) => (
                    <option key={t} value={t}>{t}</option>
                  ))}
                </select>
              </label>
              <label>
                Formato
                <select className="w-full rounded border p-1" value={dl.modo} onChange={(e) => setDl({ ...dl, modo: e.target.value })}>
                  <option value="uno">Un solo PDF</option>
                  <option value="por_talle">Un PDF por talle (ZIP)</option>
                </select>
              </label>
              <a
                className="col-span-2 rounded-lg bg-sage px-4 py-2 text-center text-white"
                href={pdfUrl(proyecto.id, dl)}
              >
                Descargar
              </a>
            </div>
          </details>
        </section>
      </div>
    </main>
  );
}
