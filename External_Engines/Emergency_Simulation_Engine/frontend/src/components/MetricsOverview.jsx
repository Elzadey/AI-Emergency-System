import React from 'react';
import { Flame, Thermometer, Wind, Activity, Cpu, AlertTriangle, ShieldAlert } from 'lucide-react';

export default function MetricsOverview({ stats = {}, emergencyMode }) {
  const {
    active_fires = 0,
    max_temperature = 22.0,
    max_smoke_density = 0.0,
    sensor_health = 100.0,
    total_sensors = 26,
    triggered_sensors = 0,
    esp32_online = 7
  } = stats;

  return (
    <div className="grid grid-cols-2 md:grid-cols-3 lg:grid-cols-6 gap-3 my-4">
      
      {/* 1. Active Fires */}
      <div className={`p-4 rounded-xl glass-panel transition-all ${
        active_fires > 0 ? 'border-red-500/80 bg-red-950/40 shadow-[0_0_20px_rgba(239,68,68,0.3)]' : 'border-slate-800'
      }`}>
        <div className="flex items-center justify-between text-slate-400 text-xs font-tech font-semibold">
          <span>ACTIVE FIRES</span>
          <Flame className={`w-4 h-4 ${active_fires > 0 ? 'text-red-500 flame-anim' : 'text-slate-500'}`} />
        </div>
        <div className="mt-2 flex items-baseline justify-between">
          <span className={`text-2xl font-tech font-bold ${active_fires > 0 ? 'text-red-400' : 'text-slate-100'}`}>
            {active_fires}
          </span>
          <span className={`text-[10px] font-semibold px-2 py-0.5 rounded ${
            active_fires > 0 ? 'bg-red-500/20 text-red-400 border border-red-500/30' : 'bg-emerald-500/10 text-emerald-400'
          }`}>
            {active_fires > 0 ? 'HAZARD DETECTED' : 'CLEAR'}
          </span>
        </div>
      </div>

      {/* 2. Max Temperature */}
      <div className={`p-4 rounded-xl glass-panel transition-all ${
        max_temperature > 50 ? 'border-amber-500/80 bg-amber-950/30' : 'border-slate-800'
      }`}>
        <div className="flex items-center justify-between text-slate-400 text-xs font-tech font-semibold">
          <span>MAX TEMP</span>
          <Thermometer className={`w-4 h-4 ${max_temperature > 50 ? 'text-amber-400 animate-pulse' : 'text-cyan-400'}`} />
        </div>
        <div className="mt-2 flex items-baseline justify-between">
          <span className={`text-2xl font-tech font-bold ${max_temperature > 50 ? 'text-amber-400' : 'text-slate-100'}`}>
            {max_temperature}°C
          </span>
          <span className="text-xs text-slate-400 font-mono-code">
            {max_temperature > 50 ? 'ELEVATED' : 'NORMAL'}
          </span>
        </div>
      </div>

      {/* 3. Smoke Density */}
      <div className={`p-4 rounded-xl glass-panel transition-all ${
        max_smoke_density > 0.3 ? 'border-purple-500/80 bg-purple-950/30' : 'border-slate-800'
      }`}>
        <div className="flex items-center justify-between text-slate-400 text-xs font-tech font-semibold">
          <span>SMOKE DENSITY</span>
          <Wind className={`w-4 h-4 ${max_smoke_density > 0.3 ? 'text-purple-400 animate-pulse' : 'text-slate-400'}`} />
        </div>
        <div className="mt-2 flex items-baseline justify-between">
          <span className={`text-2xl font-tech font-bold ${max_smoke_density > 0.3 ? 'text-purple-300' : 'text-slate-100'}`}>
            {Math.round(max_smoke_density * 100)}%
          </span>
          <span className="text-xs text-slate-400 font-mono-code">
            {max_smoke_density > 0.3 ? 'DANGER' : 'CLEAR'}
          </span>
        </div>
      </div>

      {/* 4. Sensor Health */}
      <div className="p-4 rounded-xl glass-panel border-slate-800">
        <div className="flex items-center justify-between text-slate-400 text-xs font-tech font-semibold">
          <span>SENSOR HEALTH</span>
          <Activity className="w-4 h-4 text-emerald-400" />
        </div>
        <div className="mt-2 flex items-baseline justify-between">
          <span className="text-2xl font-tech font-bold text-slate-100">
            {sensor_health}%
          </span>
          <span className="text-[10px] text-slate-400 font-mono-code">
            {triggered_sensors}/{total_sensors} ALARM
          </span>
        </div>
      </div>

      {/* 5. ESP32 Nodes */}
      <div className="p-4 rounded-xl glass-panel border-slate-800">
        <div className="flex items-center justify-between text-slate-400 text-xs font-tech font-semibold">
          <span>ESP32 NODES</span>
          <Cpu className="w-4 h-4 text-cyan-400" />
        </div>
        <div className="mt-2 flex items-baseline justify-between">
          <span className="text-2xl font-tech font-bold text-slate-100">
            {esp32_online}
          </span>
          <span className="text-[10px] text-emerald-400 font-mono-code bg-emerald-950/60 px-1.5 py-0.5 rounded">
            ALL ONLINE
          </span>
        </div>
      </div>

      {/* 6. Evacuation Mode */}
      <div className={`p-4 rounded-xl glass-panel transition-all ${
        emergencyMode ? 'border-red-500 bg-red-950/50 glow-red' : 'border-slate-800'
      }`}>
        <div className="flex items-center justify-between text-slate-400 text-xs font-tech font-semibold">
          <span>LED GUIDANCE</span>
          <ShieldAlert className={`w-4 h-4 ${emergencyMode ? 'text-red-400' : 'text-emerald-400'}`} />
        </div>
        <div className="mt-2 flex items-baseline justify-between">
          <span className={`text-xl font-tech font-bold ${emergencyMode ? 'text-red-400' : 'text-emerald-400'}`}>
            {emergencyMode ? 'EVACUATION' : 'MONITORING'}
          </span>
          <span className="text-[10px] text-slate-400 font-mono-code">
            {emergencyMode ? 'ACTIVE' : 'READY'}
          </span>
        </div>
      </div>

    </div>
  );
}
