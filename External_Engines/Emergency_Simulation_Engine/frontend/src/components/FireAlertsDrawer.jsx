import React from 'react';
import { Flame, ShieldAlert, AlertTriangle, Zap, CheckCircle2 } from 'lucide-react';

export default function FireAlertsDrawer({ fires = [], rooms = [], onEvacuate, onReset }) {
  if (!fires || fires.length === 0) {
    return (
      <div className="glass-panel rounded-2xl p-4 border border-slate-800 flex items-center justify-between">
        <div className="flex items-center gap-3">
          <div className="p-2 rounded-lg bg-emerald-500/10 border border-emerald-500/30 text-emerald-400">
            <CheckCircle2 className="w-5 h-5" />
          </div>
          <div>
            <h3 className="font-tech font-bold text-sm text-slate-100">FIRE & HAZARD ALERTS: NO ACTIVE INCIDENTS</h3>
            <p className="text-xs text-slate-400">All 12 industrial zones operating normally within safety parameters.</p>
          </div>
        </div>

        <button
          onClick={onEvacuate}
          className="px-3 py-1.5 bg-slate-800 hover:bg-slate-700 text-slate-300 text-xs font-tech font-semibold rounded-lg border border-slate-700 transition-colors"
        >
          DRILL TEST EVACUATION
        </button>
      </div>
    );
  }

  return (
    <div className="glass-panel-danger rounded-2xl p-4 mb-4 border border-red-500/70 shadow-[0_0_30px_rgba(239,68,68,0.3)]">
      
      <div className="flex flex-col md:flex-row items-start md:items-center justify-between gap-4 border-b border-red-500/40 pb-3 mb-3">
        <div className="flex items-center gap-3">
          <div className="p-2 rounded-xl bg-red-600 text-white animate-bounce">
            <Flame className="w-6 h-6" />
          </div>
          <div>
            <h3 className="font-tech font-bold text-base text-red-400 tracking-wide flex items-center gap-2">
              EMERGENCY FIRE ALARM ACTIVE ({fires.length} INCIDENT{fires.length > 1 ? 'S' : ''})
            </h3>
            <p className="text-xs text-red-200/80">
              Addressable LED Emergency Guidance paths updated automatically across facility network.
            </p>
          </div>
        </div>

        <div className="flex items-center gap-3 w-full md:w-auto">
          <button
            onClick={onEvacuate}
            className="flex-1 md:flex-none px-4 py-2 bg-red-600 hover:bg-red-500 text-white font-tech font-bold text-xs rounded-xl shadow-lg flex items-center justify-center gap-2 border border-red-400 transition-all glow-red"
          >
            <ShieldAlert className="w-4 h-4" />
            <span>DISPATCH FACILITY EVACUATION</span>
          </button>

          <button
            onClick={onReset}
            className="flex-1 md:flex-none px-4 py-2 bg-slate-900 hover:bg-slate-800 text-slate-200 font-tech font-bold text-xs rounded-xl border border-slate-700 transition-all"
          >
            DISPATCH SUPPRESSION / CLEAR
          </button>
        </div>
      </div>

      {/* Incident List */}
      <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-3">
        {fires.map((fire) => {
          // Find matching room
          const matchedRoom = rooms.find(r => {
            const [rx, ry, rw, rh] = r.rect;
            return fire.pos[0] >= rx && fire.pos[0] <= rx + rw && fire.pos[1] >= ry && fire.pos[1] <= ry + rh;
          });

          return (
            <div key={fire.id} className="bg-red-950/70 border border-red-500/60 rounded-xl p-3 flex items-center justify-between">
              <div>
                <span className="text-xs font-mono-code text-red-300 font-bold">{fire.id.toUpperCase()}</span>
                <h4 className="font-tech font-bold text-sm text-white">
                  {matchedRoom ? matchedRoom.name : 'Corridor Zone'}
                </h4>
                <p className="text-[11px] text-red-200 font-mono-code">
                  POS: [{Math.round(fire.pos[0])}, {Math.round(fire.pos[1])}] | RADIUS: {Math.round(fire.radius)}m
                </p>
              </div>

              <span className="text-xs font-tech font-bold px-2 py-1 bg-red-600/40 text-red-200 border border-red-500/50 rounded-lg">
                CRITICAL
              </span>
            </div>
          );
        })}
      </div>

    </div>
  );
}
