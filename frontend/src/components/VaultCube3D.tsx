interface VaultCube3DProps {
  size?: "sm" | "md" | "lg";
}

const SIZE_MAP = {
  sm: { box: 34, depth: 17, font: "text-xs", sub: "hidden", ring1: 0, ring2: 0 },
  md: { box: 84, depth: 42, font: "text-xl", sub: "text-[9px]", ring1: 128, ring2: 152 },
  lg: { box: 132, depth: 66, font: "text-3xl", sub: "text-[11px]", ring1: 210, ring2: 248 },
} as const;

export function VaultCube3D({ size = "lg" }: VaultCube3DProps) {
  const cfg = SIZE_MAP[size];
  const d = cfg.depth;

  const faces = [
    { label: "قَ", sub: "VAULT", transform: `translateZ(${d}px)` },
    { label: "3-WAY", sub: "MATCH", transform: `rotateY(180deg) translateZ(${d}px)` },
    { label: "DR=CR", sub: "LEDGER", transform: `rotateY(90deg) translateZ(${d}px)` },
    { label: "14x", sub: "RULES", transform: `rotateY(-90deg) translateZ(${d}px)` },
    { label: "SHA", sub: "256", transform: `rotateX(90deg) translateZ(${d}px)` },
    { label: "VAT", sub: "EG·SA·AE", transform: `rotateX(-90deg) translateZ(${d}px)` },
  ];

  return (
    <div
      className="cube-stage"
      style={{
        width: size === "sm" ? 40 : cfg.ring2 || cfg.box + 40,
        height: size === "sm" ? 40 : cfg.box + 56,
      }}
      aria-hidden="true"
    >
      {cfg.ring1 > 0 && (
        <>
          <div
            className="cube-orbit-ring"
            style={{ width: cfg.ring1, height: cfg.ring1 }}
          />
          <div
            className="cube-orbit-ring-2"
            style={{ width: cfg.ring2, height: cfg.ring2 }}
          />
          <div
            className="cube-shadow"
            style={{ width: cfg.box * 1.15, height: 22 }}
          />
        </>
      )}

      <div className="cube-3d" style={{ width: cfg.box, height: cfg.box }}>
        {faces.map((f) => (
          <div
            key={f.label}
            className="cube-face"
            style={{ transform: f.transform }}
          >
            <span
              className={`${cfg.font} font-extrabold tracking-tight text-emerald-200 drop-shadow-[0_0_12px_rgba(52,211,153,0.7)]`}
            >
              {size === "sm" ? "قَ" : f.label}
            </span>
            {size !== "sm" && (
              <span className={`${cfg.sub} font-mono tracking-widest text-sky-300/80 mt-0.5`}>
                {f.sub}
              </span>
            )}
          </div>
        ))}
      </div>
    </div>
  );
}
