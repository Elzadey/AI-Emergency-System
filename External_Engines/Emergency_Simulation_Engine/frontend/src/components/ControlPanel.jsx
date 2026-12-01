import React, { useState } from 'react';
import { Flame, ShieldAlert, RefreshCw, Sliders, Play } from 'lucide-react';

export default function ControlPanel({ rooms = [], onTriggerFire, onEvacuate, onReset }) {
  const [selectedRoom, setSelectedRoom] = useState(rooms[0]?.id || 'room_mfg_a');

  return (
    <div className="glass-panel rounded-2xl p-4 border border-slate-800 flex flex-col h-full shadow-2xl">
      
      <div className="flex items-center gap-2 pb-3 border-b border-slate-800">
        <Sliders className="w-4 h-4 text-cyan-400" />
        <h2 className="font-tech font-bold text-slate-100 text-base">
          SIMULATION & HAZARD CONTROL CONSOLE
        </h2>
      </div>

      <div className="mt-4 space-y-4">
        
        {/* Trigger Fire Section */}
        <div className="bg-slate-900/60 p-3 rounded-xl border border-slate-800 space-y-2">
          <label className="text-xs font-tech font-bold text-slate-300 block">
            MANUAL HAZARD INJECTION (TRIGGER FIRE)
          </label>

          <div className="flex gap-2">
            <select
              value={selectedRoom}
              onChange={(e) => setSelectedRoom(e.target.value)}
              className="flex-1 bg-slate-950 border border-slate-800 text-slate-200 text-xs rounded-xl px-3 py-2 font-mono-code focus:outline-none focus:border-red-500"
            >
              {rooms.map((r) => (
                <option key={r.id} value={r.id}>
                  {r.name} ({r.type})
                </option>
              ))}
            </select>

            <button
              onClick={() => onTriggerFire(selectedRoom)}
              className="px-4 py-2 bg-red-600 hover:bg-red-500 text-white font-tech font-bold text-xs rounded-xl shadow border border-red-400 flex items-center gap-1.5 transition-all"
            >
              <Flame className="w-4 h-4" />
              <span>SPAWN FIRE</span>
            </button>
          </div>
        </div>

        {/* Global Emergency Mode */}
        <div className="bg-slate-900/60 p-3 rounded-xl border border-slate-800 flex items-center justify-between">
          <div>
            <h4 className="font-tech font-bold text-xs text-slate-200">FACILITY EVACUATION ALARM</h4>
            <p className="text-[11px] text-slate-400">Activates LED corridor exit pathing globally.</p>
          </div>

          <button
            onClick={onEvacuate}
            className="px-4 py-2 bg-amber-600 hover:bg-amber-500 text-white font-tech font-bold text-xs rounded-xl shadow border border-amber-400 flex items-center gap-1.5 transition-all"
          >
            <ShieldAlert className="w-4 h-4" />
            <span>TOGGLE EVAC</span>
          </button>
        </div>

        {/* Full System Reset */}
        <div className="bg-slate-900/60 p-3 rounded-xl border border-slate-800 flex items-center justify-between">
          <div>
            <h4 className="font-tech font-bold text-xs text-slate-200">RESTORE SYSTEM BASELINE</h4>
            <p className="text-[11px] text-slate-400">Clears active fires, smoke & resets sensor alarms.</p>
          </div>

          <button
            onClick={onReset}
            className="px-4 py-2 bg-slate-800 hover:bg-slate-700 text-slate-200 font-tech font-bold text-xs rounded-xl shadow border border-slate-700 flex items-center gap-1.5 transition-all"
          >
            <RefreshCw className="w-4 h-4" />
            <span>RESET TWIN</span>
          </button>
        </div>

      </div>

    </div>
  );
}
