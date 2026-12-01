import React, { useState, useEffect, useRef } from 'react';
import { Terminal, Pause, Play, Trash2, Search, ArrowDownCircle } from 'lucide-react';

export default function TerminalLogFeed({ logs = [] }) {
  const [autoScroll, setAutoScroll] = useState(true);
  const [filterQuery, setFilterQuery] = useState('');
  const consoleContainerRef = useRef(null);

  useEffect(() => {
    if (autoScroll && consoleContainerRef.current) {
      consoleContainerRef.current.scrollTop = consoleContainerRef.current.scrollHeight;
    }
  }, [logs, autoScroll]);

  const filteredLogs = logs.filter(log => {
    if (!filterQuery) return true;
    const q = filterQuery.toLowerCase();
    return (
      log.timestamp?.toLowerCase().includes(q) ||
      log.type?.toLowerCase().includes(q) ||
      JSON.stringify(log.details || {}).toLowerCase().includes(q) ||
      log.level?.toLowerCase().includes(q)
    );
  });

  return (
    <div className="glass-panel rounded-2xl p-4 border border-slate-800 flex flex-col h-full shadow-2xl">
      
      {/* Terminal Header */}
      <div className="flex items-center justify-between pb-3 border-b border-slate-800">
        <div className="flex items-center gap-2">
          <Terminal className="w-4 h-4 text-emerald-400" />
          <h2 className="font-tech font-bold text-slate-100 text-base">
            LIVE SYSTEM TERMINAL LOG STREAM
          </h2>
        </div>

        <div className="flex items-center gap-2">
          {/* Search Filter */}
          <div className="relative hidden sm:block">
            <Search className="w-3.5 h-3.5 text-slate-500 absolute left-2.5 top-2" />
            <input
              type="text"
              placeholder="Search logs..."
              value={filterQuery}
              onChange={(e) => setFilterQuery(e.target.value)}
              className="bg-slate-900 border border-slate-800 text-slate-200 text-xs rounded-lg pl-8 pr-2 py-1 font-mono-code focus:outline-none"
            />
          </div>

          {/* Auto-scroll toggle */}
          <button
            onClick={() => setAutoScroll(!autoScroll)}
            className={`p-1.5 rounded-lg border text-xs font-mono-code flex items-center gap-1 transition-colors ${
              autoScroll ? 'bg-emerald-950/60 border-emerald-500/40 text-emerald-400' : 'bg-slate-900 border-slate-800 text-slate-400'
            }`}
            title="Toggle Auto-Scroll"
          >
            <ArrowDownCircle className="w-3.5 h-3.5" />
            <span className="hidden md:inline">{autoScroll ? 'AUTO-SCROLL' : 'PAUSED'}</span>
          </button>
        </div>
      </div>

      {/* Terminal Log Console */}
      <div ref={consoleContainerRef} className="mt-3 bg-black/90 rounded-xl p-3 border border-slate-800 font-mono-code text-xs overflow-y-auto max-h-[320px] space-y-1.5 select-text shadow-inner">
        {filteredLogs.length === 0 ? (
          <div className="text-slate-600 italic py-4 text-center">
            Waiting for live simulation event bus logs...
          </div>
        ) : (
          filteredLogs.map((log, idx) => {
            let textColor = 'text-emerald-400';
            let badgeBg = 'bg-emerald-500/10 text-emerald-400 border-emerald-500/30';
            
            if (log.level === 'CRITICAL' || log.type.includes('Fire') || log.type.includes('Emergency')) {
              textColor = 'text-red-400 font-bold';
              badgeBg = 'bg-red-500/20 text-red-400 border-red-500/40';
            } else if (log.level === 'WARNING' || log.type.includes('Sensor') || log.type.includes('Smoke')) {
              textColor = 'text-amber-400';
              badgeBg = 'bg-amber-500/20 text-amber-400 border-amber-500/40';
            }

            const dataStr = log.details && Object.keys(log.details).length > 0 ? ` - ${JSON.stringify(log.details)}` : '';

            return (
              <div key={log.id || idx} className="flex items-start gap-2 leading-relaxed hover:bg-slate-900/50 p-1 rounded transition-colors">
                <span className="text-slate-500 select-none">[{log.timestamp}]</span>
                <span className={`px-1.5 py-0.5 text-[10px] rounded border font-tech font-bold ${badgeBg}`}>
                  {log.type}
                </span>
                <span className={`flex-1 break-all ${textColor}`}>
                  {dataStr || 'Event dispatched'}
                </span>
              </div>
            );
          })
        )}
      </div>

    </div>
  );
}
