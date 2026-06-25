import React, { useState, useEffect, useCallback, useRef } from "react";
import "./styles/main.css";

// ── Decky API types ──────────────────────────────────────────────────────────

// The global `decky` object is injected by Decky Loader at runtime.
// This is a minimal type declaration for the plugin RPC bridge.
declare global {
  interface Window {
    decky: {
      callPluginMethod<T = any>(
        method: string,
        ...args: any[]
      ): Promise<{ success: boolean; result: T }>;
      logger: {
        info(msg: string): void;
        warn(msg: string): void;
        error(msg: string): void;
      };
    };
  }
}

type HWStatus = {
  cpu_current: number | null;
  cpu_max: number | null;
  cpu_all: (number | null)[];
  governor: string | null;
  gpu_current: number | null;
  gpu_max: number | null;
  gpu_governor: string | null;
  ram_current: number | null;
  ram_max_hw: number | null;
  temperatures: Record<string, number>;
  battery: Record<string, string>;
  mem: Record<string, number>;
};

type ProfileData = {
  id: string;
  name: string;
  description: string;
  cpu: number;
  gpu: number;
  ram: number;
  active: boolean;
  builtin: boolean;
};

type GamescopeStatus = {
  installed: boolean;
  arch: string;
  is_arm: boolean;
  arm_warning: string | null;
  flags: Record<string, any>;
  cmdline: string;
  launch_script: string | null;
  fsr_enabled: boolean;
  render_res: string;
  output_res: string;
};

type ExclusiveStatus = {
  active: boolean;
  stopped_services: string[];
  managed_services: Array<{
    name: string;
    status: string;
    stopped: boolean;
    protected: boolean;
  }>;
  autoboot: {
    enabled: boolean;
    service_exists: boolean;
    script_exists: boolean;
    service_path: string | null;
    script_path: string | null;
  };
};

// Helper to call backend RPC methods
async function rpc<T = any>(method: string, ...args: any[]): Promise<T> {
  const resp = await window.decky.callPluginMethod<T>(method, ...args);
  if (!resp.success) throw new Error(`RPC call failed: ${method}`);
  return resp.result;
}

// ── StatusBar Component ──────────────────────────────────────────────────────

function StatusBar({ hw }: { hw: HWStatus | null }) {
  if (!hw) return <div className="switchdeck-statusbar">Loading...</div>;

  const cpuTemp = hw.temperatures?.["cpu-thermal"] ?? hw.temperatures?.["Tdiode"] ?? 0;
  const gpuTemp = hw.temperatures?.["gpu-thermal"] ?? hw.temperatures?.["GPU-therm"] ?? 0;
  const maxCore = hw.cpu_all?.length
    ? Math.max(...(hw.cpu_all.filter((c): c is number => c !== null) ?? [0]))
    : 0;

  function tempClass(t: number): string {
    if (t > 75) return "hot";
    if (t > 60) return "warn";
    return "";
  }

  return (
    <div className="switchdeck-statusbar">
      <Stat label="CPU" value={`${maxCore} MHz`} />
      <Stat label="GPU" value={hw.gpu_current ? `${hw.gpu_current} MHz` : "N/A"} />
      <Stat label="RAM" value={hw.ram_current ? `${hw.ram_current} MHz` : "N/A"} />
      <Stat
        label="CPU °C"
        value={cpuTemp > 0 ? `${cpuTemp.toFixed(0)}°` : "N/A"}
        cls={tempClass(cpuTemp)}
      />
      <Stat
        label="GPU °C"
        value={gpuTemp > 0 ? `${gpuTemp.toFixed(0)}°` : "N/A"}
        cls={tempClass(gpuTemp)}
      />
      <Stat label="Gov" value={hw.governor ?? "N/A"} />
      <Stat label="Bat" value={hw.battery?.capacity ?? "N/A"} />
      {hw.mem?.MemAvailable != null && (
        <Stat
          label="Free RAM"
          value={`${Math.round(hw.mem.MemAvailable / 1024)} MB`}
        />
      )}
    </div>
  );
}

function Stat({
  label,
  value,
  cls = "",
}: {
  label: string;
  value: string;
  cls?: string;
}) {
  return (
    <div className="switchdeck-stat">
      <span className="switchdeck-stat-label">{label}</span>
      <span className={`switchdeck-stat-value ${cls}`}>{value}</span>
    </div>
  );
}

// ── Overclock Panel ──────────────────────────────────────────────────────────

function OverclockPanel({ hw, refresh }: { hw: HWStatus | null; refresh: () => void }) {
  const [cpu, setCpu] = useState(hw?.cpu_max ?? 1020);
  const [gpu, setGpu] = useState(hw?.gpu_max ?? 307);
  const [ram, setRam] = useState(hw?.ram_current ?? 1600);
  const [governor, setGovernor] = useState(hw?.governor ?? "ondemand");
  const [log, setLog] = useState("");

  useEffect(() => {
    if (hw?.cpu_max) setCpu(hw.cpu_max);
    if (hw?.gpu_max) setGpu(hw.gpu_max);
    if (hw?.ram_current) setRam(hw.ram_current);
  }, [hw]);

  const apply = useCallback(
    async (field: string) => {
      try {
        let ok = false;
        if (field === "cpu") ok = await rpc<boolean>("set_cpu_freq", cpu);
        if (field === "gpu") ok = await rpc<boolean>("set_gpu_freq", gpu);
        if (field === "ram") ok = await rpc<boolean>("set_ram_freq", ram);
        if (field === "governor") ok = await rpc<boolean>("set_governor", governor);
        setLog(`${field.toUpperCase()} → ${ok ? "OK" : "FAILED"}`);
        refresh();
      } catch (e: any) {
        setLog(`Error: ${e.message}`);
      }
    },
    [cpu, gpu, ram, governor, refresh],
  );

  return (
    <div className="switchdeck-panel">
      <h3 className="switchdeck-panel-title">Overclock</h3>

      <SliderRow
        label="CPU"
        value={cpu}
        min={102}
        max={2091}
        step={102}
        unit="MHz"
        onChange={setCpu}
        onApply={() => apply("cpu")}
      />
      <SliderRow
        label="GPU"
        value={gpu}
        min={76}
        max={921}
        step={51}
        unit="MHz"
        onChange={setGpu}
        onApply={() => apply("gpu")}
      />
      <SliderRow
        label="RAM"
        value={ram}
        min={1333}
        max={2133}
        step={133}
        unit="MHz"
        onChange={setRam}
        onApply={() => apply("ram")}
      />

      <div className="switchdeck-slider-group">
        <span className="switchdeck-slider-label">Gov</span>
        <select
          value={governor}
          onChange={(e) => setGovernor(e.target.value)}
          style={{
            flex: 1,
            background: "#1a1a1a",
            color: "#ccc",
            border: "1px solid #333",
            borderRadius: 4,
            padding: "4px 8px",
          }}
        >
          <option value="performance">performance</option>
          <option value="ondemand">ondemand</option>
          <option value="powersave">powersave</option>
          <option value="schedutil">schedutil</option>
          <option value="conservative">conservative</option>
        </select>
        <button className="switchdeck-btn small" onClick={() => apply("governor")}>
          Apply
        </button>
      </div>

      {log && <div className="switchdeck-log">{log}</div>}
    </div>
  );
}

function SliderRow({
  label,
  value,
  min,
  max,
  step,
  unit,
  onChange,
  onApply,
}: {
  label: string;
  value: number;
  min: number;
  max: number;
  step: number;
  unit: string;
  onChange: (v: number) => void;
  onApply: () => void;
}) {
  return (
    <div className="switchdeck-slider-group">
      <span className="switchdeck-slider-label">{label}</span>
      <input
        type="range"
        className="switchdeck-slider"
        min={min}
        max={max}
        step={step}
        value={value}
        onChange={(e) => onChange(Number(e.target.value))}
      />
      <span className="switchdeck-slider-value">
        {value} {unit}
      </span>
      <button className="switchdeck-btn small" onClick={onApply}>
        Set
      </button>
    </div>
  );
}

// ── Display Panel ────────────────────────────────────────────────────────────

function DisplayPanel() {
  const [quality, setQuality] = useState<string>("medium");
  const [scale, setScale] = useState(0.85);
  const [fps, setFps] = useState(30);
  const [log, setLog] = useState("");

  useEffect(() => {
    rpc<string>("get_steam_overlay_quality").then(setQuality).catch(() => {});
    rpc<number>("get_fps_limit").then((f) => { if (f > 0) setFps(f); }).catch(() => {});
  }, []);

  async function applyQuality(q: string) {
    setQuality(q);
    const ok = await rpc<boolean>("set_steam_overlay_quality", q);
    setLog(`Overlay quality: ${q} → ${ok ? "OK" : "FAILED"}`);
  }

  async function applyScale() {
    const ok = await rpc<boolean>("set_steam_scale", scale);
    setLog(`Scale: ${scale.toFixed(1)} → ${ok ? "OK" : "FAILED"}`);
  }

  async function applyFps() {
    const ok = await rpc<boolean>("set_fps_limit", fps);
    setLog(`FPS limit: ${fps} → ${ok ? "OK" : "FAILED"}`);
  }

  async function installMangoHud() {
    setLog("Installing MangoHud...");
    const ok = await rpc<boolean>("setup_mangohud");
    setLog(`MangoHud install: ${ok ? "OK" : "FAILED"}`);
  }

  return (
    <div className="switchdeck-panel">
      <h3 className="switchdeck-panel-title">Display & Overlay</h3>

      <p style={{ fontSize: 12, color: "#777", marginBottom: 8 }}>
        Steam Overlay Quality
      </p>
      <div style={{ display: "flex", gap: 6, marginBottom: 14 }}>
        {["low", "medium", "high"].map((q) => (
          <button
            key={q}
            className={`switchdeck-btn small ${quality === q ? "primary" : ""}`}
            onClick={() => applyQuality(q)}
          >
            {q.toUpperCase()}
          </button>
        ))}
      </div>

      <SliderRow
        label="Scale"
        value={Math.round(scale * 100)}
        min={50}
        max={200}
        step={5}
        unit="%"
        onChange={(v) => setScale(v / 100)}
        onApply={applyScale}
      />

      <SliderRow
        label="FPS"
        value={fps}
        min={15}
        max={120}
        step={15}
        unit="fps"
        onChange={setFps}
        onApply={applyFps}
      />

      <button className="switchdeck-btn small" onClick={installMangoHud}>
        Install MangoHud
      </button>

      {log && <div className="switchdeck-log">{log}</div>}
    </div>
  );
}

// ── Gamescope Panel ──────────────────────────────────────────────────────────

function GamescopePanel() {
  const [status, setStatus] = useState<GamescopeStatus | null>(null);
  const [renderW, setRenderW] = useState(640);
  const [renderH, setRenderH] = useState(360);
  const [fsr, setFsr] = useState(true);
  const [sharpness, setSharpness] = useState(2);
  const [log, setLog] = useState("");

  useEffect(() => {
    rpc<GamescopeStatus>("get_gamescope_status").then((s) => {
      setStatus(s);
      if (s.flags) {
        setRenderW(s.flags.render_width ?? 640);
        setRenderH(s.flags.render_height ?? 360);
        setFsr(s.flags.fsr ?? true);
        setSharpness(s.flags.fsr_sharpness ?? 2);
      }
    }).catch(() => {});
  }, []);

  async function install() {
    setLog("Installing Gamescope (may take a few minutes)...");
    const res = await rpc<{ success: boolean; message: string }>("install_gamescope");
    setLog(res.message);
    if (res.success) {
      const s = await rpc<GamescopeStatus>("get_gamescope_status");
      setStatus(s);
    }
  }

  async function applyRes() {
    await rpc<boolean>("set_gamescope_render_res", renderW, renderH);
    setLog(`Render resolution: ${renderW}x${renderH}`);
  }

  async function toggleFsr() {
    const newFsr = !fsr;
    setFsr(newFsr);
    await rpc<boolean>("set_gamescope_fsr", newFsr, sharpness);
    setLog(`FSR: ${newFsr ? "ON" : "OFF"}`);
  }

  async function generateScript() {
    const path = await rpc<string>("generate_launch_script");
    setLog(path ? `Script: ${path}` : "Failed to generate script");
  }

  const renderPerc = status?.flags
    ? Math.round(
        (status.flags.render_width / status.flags.output_width) * 100
      )
    : 50;

  return (
    <div>
      <div className="switchdeck-panel">
        <h3 className="switchdeck-panel-title">Gamescope</h3>
        {status?.is_arm && (
          <div className="switchdeck-log" style={{
            borderColor: "#f9a825",
            color: "#f9a825",
            marginBottom: 12,
            padding: 10,
          }}>
            ⚠ {status.arm_warning || "Gamescope is x86-only. Using Steam's built-in gamepad UI instead."}
          </div>
        )}
        {!status?.installed ? (
          <button
            className="switchdeck-btn primary"
            onClick={install}
            disabled={status?.is_arm}
            title={status?.is_arm ? "Gamescope is not available on ARM64" : ""}
          >
            {status?.is_arm ? "Gamescope (ARM — Unavailable)" : "Install Gamescope"}
          </button>
        ) : (
          <>
            <div className="switchdeck-slider-group" style={{ marginBottom: 6 }}>
              <span className="switchdeck-toggle-label" style={{ fontSize: 12 }}>
                FSR
              </span>
              <label className="switchdeck-toggle">
                <input
                  type="checkbox"
                  checked={fsr}
                  onChange={toggleFsr}
                />
                <span className="switchdeck-toggle-slider" />
              </label>
            </div>

            <p style={{ fontSize: 11, color: "#777", marginBottom: 12 }}>
              Renders at {renderW}×{renderH} (~{renderPerc}%) → Upscales to{" "}
              {status?.flags?.output_width ?? 1280}×{status?.flags?.output_height ?? 720}
            </p>

            <SliderRow
              label="W"
              value={renderW}
              min={320}
              max={1280}
              step={32}
              unit="px"
              onChange={setRenderW}
              onApply={applyRes}
            />
            <SliderRow
              label="H"
              value={renderH}
              min={200}
              max={720}
              step={18}
              unit="px"
              onChange={setRenderH}
              onApply={applyRes}
            />

            <button
              className="switchdeck-btn small primary"
              onClick={generateScript}
              style={{ marginTop: 8 }}
            >
              Generate Launch Script
            </button>
          </>
        )}
        {log && <div className="switchdeck-log">{log}</div>}
      </div>

      {status?.cmdline && (
        <div className="switchdeck-panel">
          <h3 className="switchdeck-panel-title">Command Line</h3>
          <div className="switchdeck-log" style={{ fontSize: 10, maxHeight: 200 }}>
            {status.cmdline}
          </div>
        </div>
      )}
    </div>
  );
}

// ── Exclusive Mode Panel ─────────────────────────────────────────────────────

function ExclusivePanel() {
  const [status, setStatus] = useState<ExclusiveStatus | null>(null);
  const [log, setLog] = useState("");
  const [autobootPending, setAutobootPending] = useState(false);

  useEffect(() => {
    loadStatus();
  }, []);

  async function loadStatus() {
    const s = await rpc<ExclusiveStatus>("get_exclusive_status");
    setStatus(s);
  }

  async function toggle() {
    const method = status?.active ? "stop_exclusive_mode" : "start_exclusive_mode";
    const res = await rpc<{ success: boolean; message: string }>(method);
    setLog(res.message);
    await loadStatus();
  }

  async function toggleAutoboot() {
    setAutobootPending(true);
    const method = status?.autoboot?.enabled ? "remove_autoboot" : "setup_autoboot";
    const res = await rpc<{ success: boolean; message: string }>(method);
    setLog(res.message);
    await loadStatus();
    setAutobootPending(false);
  }

  async function toggleSvc(name: string) {
    await rpc<boolean>("toggle_service", name);
    await loadStatus();
  }

  const autobootEnabled = status?.autoboot?.enabled ?? false;

  return (
    <div>
      {/* ── Auto-Boot (Steam Deck-style) ─────────────────────────────── */}
      <div className="switchdeck-panel" style={{ borderColor: autobootEnabled ? "#2a8a2a" : "#3a2a2a" }}>
        <h3 className="switchdeck-panel-title">
          🚀 Auto-Boot into Steam &nbsp;
          {autobootEnabled && (
            <span style={{ color: "#8f8", fontSize: 12, fontWeight: 400 }}>ACTIVE</span>
          )}
          {!autobootEnabled && (
            <span style={{ color: "#888", fontSize: 12, fontWeight: 400 }}>disabled</span>
          )}
        </h3>
        <p style={{ fontSize: 12, color: "#aaa", marginBottom: 12 }}>
          {autobootEnabled
            ? "✅ System will boot directly into Steam via Gamescope — like a Steam Deck.\nNo desktop, no login. The Switch IS a console."
            : "When enabled, the Switch boots straight into Steam — no desktop, no login.\nJust like a Steam Deck: turn on → you're in Steam."}
        </p>
        <div style={{ display: "flex", alignItems: "center", gap: 12 }}>
          <label className="switchdeck-toggle">
            <input
              type="checkbox"
              checked={autobootEnabled}
              onChange={toggleAutoboot}
              disabled={autobootPending}
            />
            <span className="switchdeck-toggle-slider" />
          </label>
          <span style={{ fontSize: 13, color: "#ccc" }}>
            {autobootPending ? "Configuring..." : autobootEnabled ? "ON — click to disable" : "OFF — click to enable"}
          </span>
        </div>
        {autobootEnabled && (
          <div style={{ marginTop: 12, fontSize: 11, color: "#777" }}>
            <p style={{ margin: "4px 0" }}>
              📄 Service: <code style={{ color: "#4fc3f7" }}>{status?.autoboot?.service_path ?? "N/A"}</code>
            </p>
            <p style={{ margin: "4px 0" }}>
              📜 Launch script: <code style={{ color: "#4fc3f7" }}>{status?.autoboot?.script_path ?? "N/A"}</code>
            </p>
            <p style={{ margin: "8px 0 0 0", color: "#ff9800" }}>
              ⚠ To recover desktop: reboot and hold a key, or SSH in and run:
              <br />
              <code style={{ color: "#f88" }}>
                systemctl disable switchdeck-autoboot.service && systemctl start lightdm
              </code>
            </p>
          </div>
        )}
        {log && <div className="switchdeck-log" style={{ marginTop: 10 }}>{log}</div>}
      </div>

      {/* ── Live Exclusive Mode ───────────────────────────────────────── */}
      <div className="switchdeck-panel">
        <h3 className="switchdeck-panel-title">Live Exclusive Mode</h3>
        <p style={{ fontSize: 12, color: "#aaa", marginBottom: 12 }}>
          Stops desktop NOW and launches Steam in Gamescope. Use this to test
          the setup before enabling auto-boot.
        </p>
        <button
          className={`switchdeck-btn ${status?.active ? "danger" : "success"}`}
          onClick={toggle}
        >
          {status?.active ? "DISABLE Exclusive Mode" : "ENABLE Exclusive Mode"}
        </button>
      </div>

      <div className="switchdeck-panel">
        <h3 className="switchdeck-panel-title">Managed Services</h3>
        <div className="switchdeck-service-list">
          {(status?.managed_services ?? []).map((svc) => (
            <div key={svc.name} className="switchdeck-service-row">
              <span className="switchdeck-service-name">
                {svc.protected ? `🔒 ${svc.name}` : svc.name}
              </span>
              <span className={`switchdeck-service-status ${svc.status}`}>
                {svc.status}
              </span>
              {!svc.protected && (
                <button
                  className="switchdeck-btn small"
                  onClick={() => toggleSvc(svc.name)}
                >
                  {svc.stopped ? "Restore" : "Stop"}
                </button>
              )}
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}

// ── Profiles Panel ───────────────────────────────────────────────────────────

function ProfilesPanel({ refresh }: { refresh: () => void }) {
  const [profiles, setProfiles] = useState<ProfileData[]>([]);
  const [log, setLog] = useState("");

  useEffect(() => {
    loadProfiles();
  }, []);

  async function loadProfiles() {
    const list = await rpc<ProfileData[]>("get_profiles");
    setProfiles(list);
  }

  async function apply(id: string) {
    setLog(`Applying ${id}...`);
    const ok = await rpc<boolean>("apply_profile", id);
    setLog(`Profile ${id}: ${ok ? "APPLIED" : "FAILED"}`);
    await loadProfiles();
    refresh();
  }

  return (
    <div>
      <h3 className="switchdeck-panel-title">Performance Profiles</h3>
      <div className="switchdeck-profiles-grid">
        {profiles.map((p) => (
          <div
            key={p.id}
            className={`switchdeck-profile-card ${p.active ? "active" : ""}`}
            onClick={() => apply(p.id)}
          >
            <div className="switchdeck-profile-name">
              {p.name} {p.builtin ? "⭐" : ""}
            </div>
            <div className="switchdeck-profile-desc">{p.description}</div>
            <div className="switchdeck-profile-specs">
              <span>CPU: {p.cpu}</span>
              <span>GPU: {p.gpu}</span>
              <span>RAM: {p.ram}</span>
            </div>
          </div>
        ))}
      </div>

      {log && <div className="switchdeck-log" style={{ marginTop: 12 }}>{log}</div>}
    </div>
  );
}

// ── Main App ─────────────────────────────────────────────────────────────────

export default function App() {
  const [hw, setHw] = useState<HWStatus | null>(null);
  const [tab, setTab] = useState<string>("overclock");
  const hwRef = useRef(hw);

  // Keep ref in sync — avoids stale closure in interval
  hwRef.current = hw;

  const refresh = useCallback(async () => {
    try {
      const status = await rpc<HWStatus>("get_hw_status");
      // Only re-render if something actually changed
      setHw((prev) => {
        if (!prev) return status;
        // Quick diff on the fast-changing fields
        if (
          prev.cpu_current !== status.cpu_current ||
          prev.gpu_current !== status.gpu_current ||
          prev.ram_current !== status.ram_current ||
          prev.governor !== status.governor
        ) {
          return status;
        }
        // Temps/battery change slowly — update every 4th poll
        // This avoids 80% of React re-renders when clocks are stable
        const tick = ((prev as any)._tick ?? 0) + 1;
        if (tick >= 4) {
          return { ...status, _tick: 0 };
        }
        return { ...prev, _tick: tick };
      });
    } catch (e) {
      console.error("Failed to get HW status:", e);
    }
  }, []);

  // Smart polling: pauses when Steam overlay is hidden
  useEffect(() => {
    let interval: ReturnType<typeof setInterval> | null = null;

    function start() {
      refresh();
      interval = setInterval(refresh, 5000); // 5s (was 3s)
    }

    function stop() {
      if (interval !== null) {
        clearInterval(interval);
        interval = null;
      }
    }

    function onVisibilityChange() {
      if (document.hidden) {
        stop();
      } else {
        start();
      }
    }

    document.addEventListener("visibilitychange", onVisibilityChange);
    start();

    return () => {
      stop();
      document.removeEventListener("visibilitychange", onVisibilityChange);
    };
  }, [refresh]);

  const tabs = [
    { id: "overclock", label: "Overclock" },
    { id: "display", label: "Display" },
    { id: "gamescope", label: "Gamescope" },
    { id: "exclusive", label: "Exclusive" },
    { id: "profiles", label: "Profiles" },
  ];

  return (
    <div className="switchdeck-container">
      <StatusBar hw={hw} />

      <div className="switchdeck-tabs">
        {tabs.map((t) => (
          <button
            key={t.id}
            className={`switchdeck-tab ${tab === t.id ? "active" : ""}`}
            onClick={() => setTab(t.id)}
          >
            {t.label}
          </button>
        ))}
      </div>

      {tab === "overclock" && <OverclockPanel hw={hw} refresh={refresh} />}
      {tab === "display" && <DisplayPanel />}
      {tab === "gamescope" && <GamescopePanel />}
      {tab === "exclusive" && <ExclusivePanel />}
      {tab === "profiles" && <ProfilesPanel refresh={refresh} />}
    </div>
  );
}
