import React from "react";
import { AbsoluteFill, CalculateMetadataFunction, Easing, continueRender, delayRender, interpolate, staticFile, useCurrentFrame } from "remotion";

// Every word the viewer reads, on a transparent frame the cut lays over the graded picture.
// tih/media/overlays.py `overlay_props` decides what appears, where and when; this only draws it.

type Span = { at: number; to: number };
export type OverlayProps = {
  fps: number;
  width: number;
  height: number;
  durationInFrames: number;
  fonts: { serif: string; italic: string; label: string }; // file names in the public dir
  colors: { text: string; accent: string; panel: string };
  captionSize: number;
  cardLeft: number;
  captions: { text: string; start: number; end: number; top: number; words: [number, number][] | null }[];
  cards: (Span & { name: string; role: string; top: number })[];
  tags: (Span & { text: string; kind: "real" | "reported" })[];
  timeSupers: (Span & { kicker: string; text: string })[];
  title: (Span & { series: string; episode: string; name: string; place: string }) | null;
  trueCard: (Span & { lines: string[]; brand: string; tagline: string }) | null;
  bug: (Span & { text: string }) | null;
};

type C = OverlayProps["colors"];
const clampI = { extrapolateLeft: "clamp", extrapolateRight: "clamp" } as const;
const expoOut = Easing.bezier(0.16, 1, 0.3, 1);
const inOut = Easing.bezier(0.65, 0, 0.35, 1);
const SERIF = "TihSerif, serif", ITALIC = "TihItalic, serif", LABEL = "TihLabel, sans-serif";
const alpha = (color: string, a: number) => `color-mix(in srgb, ${color} ${a * 100}%, transparent)`;
const win = (t: number, at: number, to: number, inD = 0.3, outD = 0.25) =>
  Math.min(interpolate(t, [at, at + inD], [0, 1], { ...clampI, easing: expoOut }), interpolate(t, [to - outD, to], [1, 0], { ...clampI, easing: inOut }));

let loaded = false;
const useFonts = (fonts: OverlayProps["fonts"]) => {
  const [handle] = React.useState(() => delayRender("fonts"));
  React.useEffect(() => {
    if (loaded) { continueRender(handle); return; }
    Promise.all([
      new FontFace("TihSerif", `url(${staticFile(fonts.serif)})`, { weight: "600" }).load(),
      new FontFace("TihItalic", `url(${staticFile(fonts.italic)})`).load(),
      new FontFace("TihLabel", `url(${staticFile(fonts.label)})`, { weight: "600" }).load(),
    ]).then((faces) => { faces.forEach((f) => (document as any).fonts.add(f)); loaded = true; continueRender(handle); });
  }, [handle, fonts]);
};

// each word's (start, end) in seconds from the page's start: the real ones, or spread by letter count
const wordTimes = (page: OverlayProps["captions"][number], words: string[]): [number, number][] => {
  if (page.words && page.words.length === words.length) {
    return page.words.map(([a], i) => [a, i + 1 < words.length ? page.words![i + 1][0] : page.end - page.start]);
  }
  const total = words.reduce((n, w) => n + w.length + 1, 0);
  const span = page.end - page.start;
  let acc = 0;
  return words.map((w) => { const a = (acc / total) * span; acc += w.length + 1; return [a, (acc / total) * span]; });
};

const Caption: React.FC<{ t: number; page: OverlayProps["captions"][number] | undefined; size: number; c: C }> = ({ t, page, size, c }) => {
  if (!page) return null;
  const words = page.text.split(" ");
  const times = wordTimes(page, words);
  const p = win(t, page.start, page.end + 0.1, 0.12, 0.12);
  return (
    <div style={{ position: "absolute", left: 80, right: 80, top: page.top, textAlign: "center", opacity: p, transform: `translateY(${(1 - p) * 14}px)` }}>
      <span style={{ display: "inline-block", background: alpha(c.panel, 0.58), padding: "14px 30px 18px", borderRadius: 14, fontFamily: SERIF, fontWeight: 600, fontSize: size, lineHeight: 1.12, color: c.text, textShadow: "0 3px 3px rgba(0,0,0,0.55)" }}>
        {words.map((w, i) => {
          const on = t - page.start >= times[i][0] && t - page.start < times[i][1];
          return <span key={i} style={{ marginRight: 16, color: on ? c.accent : c.text, display: "inline-block", transform: on ? "scale(1.06)" : "none" }}>{w}</span>;
        })}
      </span>
    </div>
  );
};

const NameCard: React.FC<{ t: number; d: OverlayProps["cards"][number]; left: number; c: C }> = ({ t, d, left, c }) => {
  const p = win(t, d.at, d.to, 0.4, 0.3);
  if (p <= 0) return null;
  const rule = interpolate(t, [d.at + 0.05, d.at + 0.55], [0, 1], { ...clampI, easing: expoOut });
  return (
    <div style={{ position: "absolute", left, top: d.top, opacity: p, transform: `translateX(${(1 - p) * -60}px)` }}>
      <div style={{ background: alpha(c.panel, 0.78), padding: "20px 34px 22px 30px", borderRadius: 6, borderLeft: `8px solid ${c.accent}` }}>
        <div style={{ fontFamily: LABEL, fontWeight: 600, fontSize: 50, color: c.accent, letterSpacing: "0.1em", lineHeight: 1.05 }}>{d.name}</div>
        <div style={{ height: 4, width: `${rule * 100}%`, background: c.accent, opacity: 0.7, margin: "12px 0 10px" }} />
        <div style={{ fontFamily: SERIF, fontWeight: 600, fontSize: 40, color: c.text, lineHeight: 1.1 }}>{d.role}</div>
      </div>
    </div>
  );
};

const Tag: React.FC<{ t: number; d: OverlayProps["tags"][number]; left: number; c: C }> = ({ t, d, left, c }) => {
  const p = win(t, d.at, d.to, 0.2, 0.25);
  if (p <= 0) return null;
  const sp = interpolate(t, [d.at, d.at + 0.25], [0, 1], { ...clampI, easing: expoOut });
  const col = d.kind === "real" ? c.text : c.accent;
  const parts = d.text.split(" · ");
  const [a, b] = parts.length > 1 && d.text.length > 26 ? [parts[0], parts.slice(1).join(" · ")] : [d.text, ""];
  return (
    <div style={{ position: "absolute", left, top: 1114, opacity: p, transform: `scale(${1.14 - 0.14 * sp})`, transformOrigin: "0% 50%" }}>
      <div style={{ display: "inline-block", border: `4px solid ${col}`, background: alpha(c.panel, 0.7), padding: "10px 22px", borderRadius: 6, fontFamily: LABEL, fontWeight: 600, fontSize: 38, letterSpacing: "0.1em", color: col, lineHeight: 1.18 }}>
        <div>{a}</div>{b ? <div>{b}</div> : null}
      </div>
    </div>
  );
};

const TimeSuper: React.FC<{ t: number; d: OverlayProps["timeSupers"][number]; c: C }> = ({ t, d, c }) => {
  const p = win(t, d.at, d.to);
  if (p <= 0) return null;
  return (
    <div style={{ position: "absolute", left: 0, right: 0, top: 340, textAlign: "center", opacity: p }}>
      {d.kicker ? <div style={{ fontFamily: LABEL, fontWeight: 600, fontSize: 30, color: c.accent, letterSpacing: "0.22em" }}>{d.kicker}</div> : null}
      <div style={{ fontFamily: LABEL, fontWeight: 600, fontSize: 36, color: c.text, letterSpacing: "0.18em", marginTop: 12 }}>{d.text}</div>
    </div>
  );
};

const Title: React.FC<{ t: number; d: NonNullable<OverlayProps["title"]>; c: C }> = ({ t, d, c }) => {
  const p = win(t, d.at, d.to, 0.6, 0.5);
  if (p <= 0) return null;
  const line = interpolate(t, [d.at + 0.2, d.at + 1.1], [0, 1], { ...clampI, easing: expoOut });
  return (
    <div style={{ position: "absolute", left: 0, right: 0, top: 800, textAlign: "center", opacity: p }}>
      <div style={{ fontFamily: LABEL, fontWeight: 600, fontSize: 38, color: c.accent, letterSpacing: "0.26em" }}>{d.series}</div>
      <div style={{ fontFamily: SERIF, fontWeight: 600, fontSize: 34, color: c.text, letterSpacing: "0.3em", marginTop: 16 }}>{d.episode}</div>
      <div style={{ width: 360 * line, height: 4, background: c.accent, margin: "22px auto" }} />
      <div style={{ fontFamily: SERIF, fontWeight: 600, fontSize: 104, color: c.text, lineHeight: 1.05, textShadow: "0 4px 14px rgba(0,0,0,0.7)" }}>{d.name}</div>
      {d.place ? <div style={{ fontFamily: LABEL, fontWeight: 600, fontSize: 36, color: c.text, letterSpacing: "0.18em", marginTop: 26 }}>{d.place}</div> : null}
    </div>
  );
};

const TrueCard: React.FC<{ t: number; d: NonNullable<OverlayProps["trueCard"]>; c: C }> = ({ t, d, c }) => {
  if (t < d.at) return null;
  const p = interpolate(t, [d.at, d.at + 0.35], [0, 1], { ...clampI, easing: expoOut });
  const thump = interpolate(t, [d.at, d.at + 0.25], [1.1, 1], { ...clampI, easing: expoOut });
  return (
    <AbsoluteFill>
      <div style={{ position: "absolute", left: 0, right: 0, top: 700, height: 480, background: alpha(c.panel, 0.94), opacity: p }} />
      <div style={{ position: "absolute", left: 60, right: 60, top: 760, textAlign: "center", transform: `scale(${thump})`, opacity: p }}>
        {d.lines.map((l, i) => <div key={i} style={{ fontFamily: SERIF, fontWeight: 600, fontSize: 72, color: c.text, lineHeight: 1.12 }}>{l}</div>)}
        <div style={{ width: 280, height: 4, background: c.accent, margin: "26px auto 18px" }} />
        {d.brand ? <div style={{ fontFamily: LABEL, fontWeight: 600, fontSize: 34, color: c.accent, letterSpacing: "0.26em" }}>{d.brand}</div> : null}
        {d.tagline ? <div style={{ fontFamily: ITALIC, fontSize: 38, color: c.text, marginTop: 10 }}>{d.tagline}</div> : null}
      </div>
    </AbsoluteFill>
  );
};

export const Overlay: React.FC<OverlayProps> = (props) => {
  useFonts(props.fonts);
  const t = useCurrentFrame() / props.fps;
  const c = props.colors;
  const page = props.captions.find((p) => t >= p.start - 0.02 && t <= p.end + 0.1);
  const card = props.trueCard;
  const bug = props.bug;
  return (
    <AbsoluteFill>
      <AbsoluteFill style={{ background: "linear-gradient(180deg, rgba(0,0,0,0) 62%, rgba(0,0,0,0.38) 100%)" }} />
      {bug && t > bug.at && t < bug.to ? <div style={{ position: "absolute", right: 56, top: 120, opacity: win(t, bug.at, bug.to, 0.5, 0.5) * 0.9, fontFamily: LABEL, fontWeight: 600, fontSize: 30, color: c.accent, letterSpacing: "0.22em" }}>{bug.text}</div> : null}
      {props.title ? <Title t={t} d={props.title} c={c} /> : null}
      {props.timeSupers.map((d, i) => <TimeSuper key={i} t={t} d={d} c={c} />)}
      {props.tags.map((d, i) => <Tag key={i} t={t} d={d} left={props.cardLeft} c={c} />)}
      {props.cards.map((d, i) => <NameCard key={i} t={t} d={d} left={props.cardLeft} c={c} />)}
      {!card || t < card.at ? <Caption t={t} page={page} size={props.captionSize} c={c} /> : null}
      {card ? <TrueCard t={t} d={card} c={c} /> : null}
    </AbsoluteFill>
  );
};

export const calculateMetadata: CalculateMetadataFunction<OverlayProps> = async ({ props }) => ({
  durationInFrames: props.durationInFrames, fps: props.fps, width: props.width, height: props.height,
});
