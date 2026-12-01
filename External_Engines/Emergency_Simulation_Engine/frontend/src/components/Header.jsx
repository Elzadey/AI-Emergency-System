import React, { useState, useEffect } from 'react';
import { ShieldAlert, ShieldCheck, Activity, Bell, Volume2, VolumeX, RefreshCw, Cpu, Radio } from 'lucide-react';

export default function Header({ emergencyMode, firebaseConnected, onReset, audioEnabled, toggleAudio, activeFiresCount }) {
  const [timeStr, setTimeStr] = useState('');

  useEffect(() => {
    const updateClock = () => {
      const now = new Date();
      setTimeStr(now.format ? now.format() : now.toLocaleTimeString('en-US', { hour12: false }));
    };
    updateClock();
    const timer = setInterval(updateClock, 1000);
    return () => clearInterval(timer);
  }, []);

  return (
    <header className="sticky top-0 z-40 bg-slate-950/90 backdrop-blur-md border-b border-slate-800 px-4 py-3 shadow-xl">
      <div className="max-w-[1800px] mx-auto flex flex-col md:flex-row items-center justify-between gap-4">
        
        {/* Brand & System Title */}
        <div className="flex items-center gap-3">
          <div className="bg-[#EE3124] text-white p-2 rounded-lg font-tech font-bold text-xl tracking-wider shadow-lg flex items-center gap-2">
            <span>HONEYWELL</span>
          </div>
          <div>
            <h1 className="text-lg font-tech font-bold text-slate-100 flex items-center gap-2">
              SAFETY COMMAND CENTER
              <span className="text-xs bg-slate-800 text-cyan-400 px-2 py-0.5 rounded border border-cyan-500/30 font-mono-code">
                DIGITAL TWIN v2.4
              </span>
            </h1>
            <p className="text-xs text-slate-400">Real-Time Sensor Telemetry & Fire Hazard Mitigation Platform</p>
          </div>
        </div>

        {/* Dynamic Evacuation Banner if Active */}
        {emergencyMode && (
          <div className="animate-pulse bg-red-600/90 text-white px-4 py-1.5 rounded-full font-tech text-sm font-bold flex items-center gap-2 border border-red-400 shadow-[0_0_20px_rgba(239,68,68,0.6)]">
            <ShieldAlert className="w-5 h-5 animate-bounce" />
            <span>EMERGENCY FACILITY EVACUATION MODE ACTIVATED</span>
          </div>
        )}

        {/* Right Status Controls */}
        <div className="flex items-center gap-4">
          
          {/* Operational Mode Badge */}
          <div className={`flex items-center gap-2 px-3 py-1.5 rounded-lg border text-xs font-tech font-semibold ${
            emergencyMode || activeFiresCount > 0
              ? 'bg-red-950/80 border-red-500 text-red-400 glow-red'
              : 'bg-emerald-950/60 border-emerald-500/40 text-emerald-400'
          }`}>
            {emergencyMode || activeFiresCount > 0 ? (
              <>
                <ShieldAlert className="w-4 h-4 text-red-400 animate-spin" />
                <span>HAZARD ALERT ({activeFiresCount} FIRES)</span>
              </>
            ) : (
              <>
                <ShieldCheck className="w-4 h-4 text-emerald-400" />
                <span>SYSTEM NORMAL</span>
              </>
            )}
          </div>

          {/* Firebase Connection Status */}
          <div className="flex items-center gap-1.5 text-xs text-slate-300 bg-slate-900 px-2.5 py-1.5 rounded-md border border-slate-800">
            <Radio className={`w-3.5 h-3.5 ${firebaseConnected ? 'text-emerald-400 animate-pulse' : 'text-slate-500'}`} />
            <span className="font-mono-code">IoT BRIDGE: {firebaseConnected ? 'CONNECTED' : 'STANDALONE'}</span>
          </div>

          {/* Clock */}
          <div className="font-mono-code text-sm font-bold text-slate-200 bg-slate-900 px-3 py-1.5 rounded-md border border-slate-800">
            {timeStr}
          </div>

          {/* Mute Audio Toggle */}
          <button 
            onClick={toggleAudio}
            title={audioEnabled ? "Mute Emergency Sirens" : "Unmute Audio Sirens"}
            className="p-2 bg-slate-900 hover:bg-slate-800 border border-slate-800 text-slate-300 hover:text-white rounded-md transition-colors"
          >
            {audioEnabled ? <Volume2 className="w-4 h-4 text-emerald-400" /> : <VolumeX className="w-4 h-4 text-slate-500" />}
          </button>

          {/* Reset System Button */}
          <button
            onClick={onReset}
            className="flex items-center gap-1.5 px-3 py-1.5 bg-slate-800 hover:bg-slate-700 text-slate-200 border border-slate-700 rounded-md text-xs font-semibold transition-colors"
          >
            <RefreshCw className="w-3.5 h-3.5" />
            <span>RESET</span>
          </button>

        </div>

      </div>
    </header>
  );
}
