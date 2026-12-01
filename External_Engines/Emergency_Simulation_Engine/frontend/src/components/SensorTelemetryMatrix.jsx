import React, { useState } from 'react';
import { Search, Flame, Wind, Thermometer, Cpu, CheckCircle, AlertOctagon, ShieldAlert } from 'lucide-react';

export default function SensorTelemetryMatrix({ sensors = [], esp32Nodes = [] }) {
  const [activeTab, setActiveTab] = useState('ALL');
  const [searchQuery, setSearchQuery] = useState('');

  // Combine sensors and ESP32 microcontroller nodes into unified telemetry grid
  const allTelemetry = [
    ...sensors.map(s => {
      let isFireType = s.type.includes('Fire');
      let isSmokeType = s.type.includes('Smoke');

      let readingVal = 'NORMAL';
      if (s.temperature !== undefined) {
        readingVal = `${Math.round(s.temperature)}°C`;
      } else if (s.smoke_density !== undefined) {
        readingVal = `${Math.round(s.smoke_density * 100)}% Smoke`;
      } else {
        readingVal = s.triggered ? '🔥 FLAME DETECTED' : 'OPTICAL FLAME';
      }

      return {
        id: s.id,
        category: isFireType ? 'FIRE' : isSmokeType ? 'SMOKE' : 'TEMP',
        type: s.type,
        room: s.room_id || 'Corridor',
        node: s.esp32_node_id,
        value: readingVal,
        battery: s.battery !== undefined ? `${s.battery}%` : 'N/A',
        triggered: s.triggered,
        pos: s.pos
      };
    }),
    ...esp32Nodes.map(n => ({
      id: n.id,
      category: 'ESP32',
      type: 'ESP32 Microcontroller Node',
      room: n.name,
      node: n.ip,
      value: `${Math.round(n.temperature || 24.5)}°C | Smoke: ${Math.round((n.smoke_density || 0) * 100)}%`,
      battery: 'MAINS POWER',
      triggered: n.flame_detected,
      pos: n.pos
    }))
  ];

  // Count triggered sensors
  const triggeredCount = allTelemetry.filter(item => item.triggered).length;

  // Sort triggered sensors to top of table
  const sortedTelemetry = [...allTelemetry].sort((a, b) => {
    if (a.triggered && !b.triggered) return -1;
    if (!a.triggered && b.triggered) return 1;
    return 0;
  });

  const filteredData = sortedTelemetry.filter(item => {
    if (activeTab === 'TRIGGERED' && !item.triggered) return false;
    if (activeTab !== 'ALL' && activeTab !== 'TRIGGERED' && item.category !== activeTab) return false;
    if (searchQuery) {
      const q = searchQuery.toLowerCase();
      return (
        item.id.toLowerCase().includes(q) ||
        item.room.toLowerCase().includes(q) ||
        item.type.toLowerCase().includes(q) ||
        item.node.toLowerCase().includes(q)
      );
    }
    return true;
  });

  return (
    <div className="glass-panel rounded-2xl p-4 border border-slate-800 flex flex-col h-full shadow-2xl">
      
      {/* Header & Tabs */}
      <div className="flex flex-col lg:flex-row items-start lg:items-center justify-between gap-3 pb-3 border-b border-slate-800">
        <div>
          <h2 className="font-tech font-bold text-slate-100 text-base flex items-center gap-2">
            SENSOR & HARDWARE TELEMETRY MATRIX
            <span className="text-xs bg-slate-800 text-slate-300 px-2 py-0.5 rounded font-mono-code">
              {allTelemetry.length} TOTAL NODES
            </span>
            {triggeredCount > 0 && (
              <span className="text-xs bg-red-600 text-white px-2 py-0.5 rounded font-mono-code font-bold animate-pulse flex items-center gap-1">
                <Flame className="w-3 h-3" /> {triggeredCount} ON FIRE / ALARM
              </span>
            )}
          </h2>
        </div>

        {/* Tab Filters */}
        <div className="flex flex-wrap items-center gap-1 bg-slate-900/90 p-1 rounded-xl border border-slate-800 text-xs font-tech font-semibold">
          {['ALL', 'TRIGGERED', 'FIRE', 'SMOKE', 'TEMP', 'ESP32'].map(tab => (
            <button
              key={tab}
              onClick={() => setActiveTab(tab)}
              className={`px-3 py-1.5 rounded-lg transition-colors flex items-center gap-1 ${
                activeTab === tab 
                  ? (tab === 'TRIGGERED' ? 'bg-red-600 text-white shadow-md' : 'bg-[#EE3124] text-white shadow-md')
                  : (tab === 'TRIGGERED' && triggeredCount > 0 ? 'text-red-400 font-bold hover:text-red-300' : 'text-slate-400 hover:text-white')
              }`}
            >
              {tab === 'TRIGGERED' && <ShieldAlert className="w-3.5 h-3.5" />}
              {tab === 'TRIGGERED' ? `ALARM (${triggeredCount})` : tab}
            </button>
          ))}
        </div>
      </div>

      {/* Active Alarm Notice Banner */}
      {triggeredCount > 0 && (
        <div className="my-3 p-3 bg-red-950/80 border border-red-500/70 rounded-xl flex items-center justify-between text-xs text-red-200">
          <div className="flex items-center gap-2 font-bold font-tech">
            <AlertOctagon className="w-4 h-4 text-red-400 animate-bounce" />
            <span>CRITICAL HAZARD DETECTED: {triggeredCount} SENSORS CURRENTLY IN TRIGGERED / FIRE ALARM STATE!</span>
          </div>
          <button 
            onClick={() => setActiveTab('TRIGGERED')}
            className="px-2.5 py-1 bg-red-600 hover:bg-red-500 text-white rounded font-bold transition-colors"
          >
            VIEW ALARM SENSORS
          </button>
        </div>
      )}

      {/* Search Input */}
      <div className="relative my-2">
        <Search className="w-4 h-4 text-slate-500 absolute left-3 top-2.5" />
        <input
          type="text"
          placeholder="Filter sensors by ID, Room, Type, or Node IP..."
          value={searchQuery}
          onChange={(e) => setSearchQuery(e.target.value)}
          className="w-full bg-slate-900/80 border border-slate-800 text-slate-200 text-xs rounded-xl pl-9 pr-4 py-2 focus:outline-none focus:border-cyan-500 font-mono-code"
        />
      </div>

      {/* Table Container */}
      <div className="overflow-x-auto overflow-y-auto max-h-[400px] border border-slate-800/80 rounded-xl">
        <table className="w-full text-left text-xs font-mono-code border-collapse">
          <thead className="sticky top-0 bg-slate-900 border-b border-slate-800 text-slate-400 font-tech font-bold uppercase text-[11px] tracking-wider z-10">
            <tr>
              <th className="py-2.5 px-3">SENSOR ID</th>
              <th className="py-2.5 px-3">TYPE</th>
              <th className="py-2.5 px-3">LOCATION / ROOM</th>
              <th className="py-2.5 px-3">READING</th>
              <th className="py-2.5 px-3">BATTERY</th>
              <th className="py-2.5 px-3 text-right">STATUS</th>
            </tr>
          </thead>

          <tbody className="divide-y divide-slate-800/60 bg-slate-950/40">
            {filteredData.length === 0 ? (
              <tr>
                <td colSpan="6" className="py-6 text-center text-slate-500 text-xs">
                  No sensors found matching current filter or search criteria.
                </td>
              </tr>
            ) : (
              filteredData.map(item => (
                <tr 
                  key={item.id} 
                  className={`hover:bg-slate-900/60 transition-colors ${
                    item.triggered ? 'bg-red-950/60 border-l-4 border-l-red-500' : ''
                  }`}
                >
                  <td className="py-2 px-3 font-bold text-slate-200 flex items-center gap-2">
                    {item.category === 'FIRE' && <Flame className={`w-3.5 h-3.5 ${item.triggered ? 'text-red-500 animate-pulse' : 'text-orange-500'}`} />}
                    {item.category === 'SMOKE' && <Wind className={`w-3.5 h-3.5 ${item.triggered ? 'text-red-400 animate-pulse' : 'text-cyan-400'}`} />}
                    {item.category === 'TEMP' && <Thermometer className={`w-3.5 h-3.5 ${item.triggered ? 'text-red-400 animate-pulse' : 'text-amber-400'}`} />}
                    {item.category === 'ESP32' && <Cpu className={`w-3.5 h-3.5 ${item.triggered ? 'text-red-400 animate-pulse' : 'text-emerald-400'}`} />}
                    <span className={item.triggered ? 'text-red-300 font-bold' : ''}>{item.id}</span>
                  </td>

                  <td className="py-2 px-3 text-slate-400">{item.type}</td>
                  <td className="py-2 px-3 text-slate-300 font-semibold">{item.room}</td>
                  <td className={`py-2 px-3 font-semibold ${item.triggered ? 'text-red-400 font-bold' : 'text-slate-200'}`}>
                    {item.value}
                  </td>
                  <td className="py-2 px-3 text-slate-400">{item.battery}</td>
                  
                  <td className="py-2 px-3 text-right">
                    <span className={`inline-flex items-center gap-1 px-2.5 py-0.5 rounded text-[10px] font-bold ${
                      item.triggered
                        ? 'bg-red-600 text-white border border-red-400 animate-pulse shadow-md'
                        : 'bg-emerald-500/10 text-emerald-400 border border-emerald-500/30'
                    }`}>
                      {item.triggered ? <AlertOctagon className="w-3 h-3" /> : <CheckCircle className="w-3 h-3" />}
                      {item.triggered ? 'FIRE ALARM!' : 'NORMAL'}
                    </span>
                  </td>
                </tr>
              ))
            )}
          </tbody>
        </table>
      </div>

    </div>
  );
}
