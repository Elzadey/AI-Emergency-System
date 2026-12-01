import React, { useState } from 'react';
import { Flame, Radio, Thermometer, Wind, AlertTriangle, LogOut, Info } from 'lucide-react';

export default function DigitalTwinMap({ rooms = [], sensors = [], esp32Nodes = [], fires = [], ledStrips = [], exits = [], onTriggerFireRoom }) {
  const [selectedEntity, setSelectedEntity] = useState(null);

  // Helper to color rooms based on thermal/fire state
  const getRoomFill = (room) => {
    if (room.active_fire || room.fire_level > 0.05) {
      return 'rgba(238, 49, 36, 0.45)';
    }
    if (room.temperature > 50.0) {
      return 'rgba(245, 158, 11, 0.35)';
    }
    if (room.smoke_density > 0.3) {
      return 'rgba(168, 85, 247, 0.3)';
    }
    return 'rgba(15, 23, 42, 0.85)';
  };

  const getRoomStroke = (room) => {
    if (room.active_fire || room.fire_level > 0.05) {
      return '#EE3124';
    }
    if (room.temperature > 50.0) {
      return '#f59e0b';
    }
    return '#334155';
  };

  return (
    <div className="glass-panel rounded-2xl p-4 border border-slate-800 relative flex flex-col h-full shadow-2xl">
      
      {/* Map Header */}
      <div className="flex items-center justify-between pb-3 mb-2 border-b border-slate-800/80">
        <div className="flex items-center gap-2">
          <div className="w-2.5 h-2.5 rounded-full bg-cyan-400 animate-ping" />
          <h2 className="font-tech font-bold text-slate-100 tracking-wide text-base">
            FACILITY DIGITAL TWIN & REAL-TIME LED EVACUATION GUIDANCE
          </h2>
        </div>

        {/* Legend */}
        <div className="hidden lg:flex items-center gap-4 text-xs font-mono-code text-slate-400">
          <div className="flex items-center gap-1.5">
            <span className="w-3 h-3 rounded-full bg-emerald-500 shadow-[0_0_8px_#10b981]" />
            <span>LED SAFE PATH</span>
          </div>
          <div className="flex items-center gap-1.5">
            <span className="w-3 h-3 rounded-full bg-amber-500 shadow-[0_0_8px_#f59e0b]" />
            <span>ALT ROUTE / SMOKE</span>
          </div>
          <div className="flex items-center gap-1.5">
            <span className="w-3 h-3 rounded-full bg-red-500 shadow-[0_0_8px_#ef4444]" />
            <span>FIRE / BLOCKED ZONE</span>
          </div>
          <div className="flex items-center gap-1.5">
            <span className="w-3 h-3 rounded-full bg-cyan-400" />
            <span>ESP32 NODE</span>
          </div>
        </div>
      </div>

      {/* SVG Map Container */}
      <div className="relative w-full aspect-[5/3] bg-[#060913] rounded-xl overflow-hidden border border-slate-800/80 shadow-inner group">
        
        <svg
          viewBox="0 0 5000 3000"
          className="w-full h-full object-contain cursor-crosshair select-none"
        >
          <defs>
            {/* Background Grid Pattern */}
            <pattern id="grid" width="200" height="200" patternUnits="userSpaceOnUse">
              <path d="M 200 0 L 0 0 0 200" fill="none" stroke="#1e293b" strokeWidth="2" strokeOpacity="0.4" />
            </pattern>

            {/* Fire Hazard Radial Gradient */}
            <radialGradient id="fireGrad" cx="50%" cy="50%" r="50%">
              <stop offset="0%" stopColor="#ff4d4d" stopOpacity="0.9" />
              <stop offset="50%" stopColor="#EE3124" stopOpacity="0.6" />
              <stop offset="100%" stopColor="#b91c1c" stopOpacity="0" />
            </radialGradient>
          </defs>

          {/* Grid Layer */}
          <rect width="5000" height="3000" fill="url(#grid)" />

          {/* Outer Perimeter Wall */}
          <rect x="80" y="80" width="4840" height="2440" fill="none" stroke="#475569" strokeWidth="24" rx="10" />

          {/* 1. Render Facility Rooms */}
          {rooms.map((room) => {
            const [x, y, w, h] = room.rect;
            const isSelected = selectedEntity?.id === room.id;
            return (
              <g 
                key={room.id} 
                onClick={() => setSelectedEntity({ type: 'Room', data: room })}
                className="cursor-pointer transition-all hover:opacity-90"
              >
                {/* Room Fill */}
                <rect
                  x={x}
                  y={y}
                  width={w}
                  height={h}
                  fill={getRoomFill(room)}
                  stroke={isSelected ? '#38bdf8' : getRoomStroke(room)}
                  strokeWidth={isSelected ? 16 : 8}
                  rx={8}
                />

                {/* Room Title & Metrics */}
                <text
                  x={x + w / 2}
                  y={y + h / 2 - 30}
                  textAnchor="middle"
                  fill="#f8fafc"
                  fontSize="72"
                  fontWeight="bold"
                  fontFamily="Chakra Petch"
                >
                  {room.name}
                </text>

                <text
                  x={x + w / 2}
                  y={y + h / 2 + 50}
                  textAnchor="middle"
                  fill={room.temperature > 50 ? '#f59e0b' : '#94a3b8'}
                  fontSize="52"
                  fontWeight="600"
                  fontFamily="JetBrains Mono"
                >
                  TEMP: {room.temperature}°C | SMOKE: {Math.round(room.smoke_density * 100)}%
                </text>

                {/* Quick Trigger Fire Button overlay */}
                <g 
                  onClick={(e) => {
                    e.stopPropagation();
                    onTriggerFireRoom(room.id);
                  }}
                  className="opacity-40 hover:opacity-100 transition-opacity cursor-pointer"
                >
                  <rect
                    x={x + w - 160}
                    y={y + 30}
                    width={130}
                    height={70}
                    fill="#EE3124"
                    rx={10}
                  />
                  <text
                    x={x + w - 95}
                    y={y + 75}
                    textAnchor="middle"
                    fill="#ffffff"
                    fontSize="32"
                    fontWeight="bold"
                    fontFamily="Chakra Petch"
                  >
                    🔥 FIRE
                  </text>
                </g>
              </g>
            );
          })}

          {/* 2. Addressable LED Corridor Guidance Paths */}
          {ledStrips.map((strip) => {
            const [sx, sy] = strip.start_pos;
            const [ex, ey] = strip.end_pos;
            
            // Draw corridor base path
            return (
              <g key={strip.id}>
                <line
                  x1={sx}
                  y1={sy}
                  x2={ex}
                  y2={ey}
                  stroke="#1e293b"
                  strokeWidth="28"
                  strokeLinecap="round"
                />

                {/* Render Segment Lights */}
                {strip.segment_states?.map((state, idx) => {
                  const count = strip.segment_states.length;
                  const ratio = count > 1 ? idx / (count - 1) : 0.5;
                  const px = sx + (ex - sx) * ratio;
                  const py = sy + (ey - sy) * ratio;

                  let color = '#334155'; // OFF
                  if (state === 'GREEN') color = '#10b981';
                  if (state === 'ORANGE') color = '#f59e0b';
                  if (state === 'RED') color = '#ef4444';
                  if (state === 'YELLOW') color = '#eab308';

                  return (
                    <circle
                      key={idx}
                      cx={px}
                      cy={py}
                      r={state === 'RED' ? 22 : 16}
                      fill={color}
                      stroke={state !== 'OFF' ? '#ffffff' : 'none'}
                      strokeWidth="4"
                      className={state === 'RED' ? 'animate-ping' : ''}
                    />
                  );
                })}
              </g>
            );
          })}

          {/* 3. Render Emergency Exits */}
          {exits.map((ex) => {
            const [x, y] = ex.pos;
            return (
              <g key={ex.id}>
                <rect
                  x={x - 20}
                  y={y - 20}
                  width={ex.width + 40}
                  height={ex.height + 40}
                  fill="#10b981"
                  rx={8}
                />
                <text
                  x={x + ex.width / 2}
                  y={y + (ex.height > 50 ? 50 : 15)}
                  textAnchor="middle"
                  fill="#ffffff"
                  fontSize="36"
                  fontWeight="bold"
                  fontFamily="Chakra Petch"
                >
                  EXIT
                </text>
              </g>
            );
          })}

          {/* 4. ESP32 Hardware IoT Nodes */}
          {esp32Nodes.map((node) => {
            const [nx, ny] = node.pos;
            return (
              <g 
                key={node.id} 
                onClick={() => setSelectedEntity({ type: 'ESP32Node', data: node })}
                className="cursor-pointer"
              >
                <circle
                  cx={nx}
                  cy={ny}
                  r="40"
                  fill="#0284c7"
                  stroke="#38bdf8"
                  strokeWidth="8"
                />
                <text
                  x={nx}
                  y={ny + 12}
                  textAnchor="middle"
                  fill="#ffffff"
                  fontSize="32"
                  fontWeight="bold"
                  fontFamily="JetBrains Mono"
                >
                  MCU
                </text>
              </g>
            );
          })}

          {/* 5. Fire Sensors & Smoke Sensors */}
          {sensors.map((s) => {
            const [sx, sy] = s.pos;
            const isAlarm = s.triggered;
            return (
              <circle
                key={s.id}
                cx={sx}
                cy={sy}
                r={isAlarm ? "32" : "20"}
                fill={isAlarm ? "#ef4444" : s.type.includes("Fire") ? "#f97316" : "#06b6d4"}
                stroke="#ffffff"
                strokeWidth="4"
                className={isAlarm ? "animate-pulse" : ""}
                onClick={() => setSelectedEntity({ type: s.type, data: s })}
              />
            );
          })}

          {/* 6. Active Fire Hazards (Expanding Flame Rings) */}
          {fires.map((f) => {
            const [fx, fy] = f.pos;
            return (
              <g key={f.id}>
                {/* Outer Danger Ring */}
                <circle
                  cx={fx}
                  cy={fy}
                  r={f.radius + 60}
                  fill="url(#fireGrad)"
                  className="animate-ping"
                />
                {/* Core Flame Circle */}
                <circle
                  cx={fx}
                  cy={fy}
                  r={f.radius}
                  fill="#EE3124"
                  stroke="#fef08a"
                  strokeWidth="12"
                />
                <text
                  x={fx}
                  y={fy + 18}
                  textAnchor="middle"
                  fill="#ffffff"
                  fontSize="54"
                  fontWeight="bold"
                >
                  🔥
                </text>
              </g>
            );
          })}

        </svg>

        {/* Selected Entity Inspector Overlay Modal */}
        {selectedEntity && (
          <div className="absolute top-4 right-4 bg-slate-900/95 border border-slate-700 p-4 rounded-xl shadow-2xl max-w-xs z-30 backdrop-blur-md">
            <div className="flex items-center justify-between border-b border-slate-800 pb-2 mb-2">
              <span className="font-tech font-bold text-sm text-cyan-400">{selectedEntity.type} Inspector</span>
              <button 
                onClick={() => setSelectedEntity(null)} 
                className="text-slate-400 hover:text-white font-bold text-xs"
              >
                ✕
              </button>
            </div>
            
            <div className="space-y-1.5 text-xs font-mono-code text-slate-300">
              <p><span className="text-slate-500">ID:</span> {selectedEntity.data.id}</p>
              {selectedEntity.data.name && <p><span className="text-slate-500">Name:</span> {selectedEntity.data.name}</p>}
              {selectedEntity.data.temperature !== undefined && <p><span className="text-slate-500">Temp:</span> {selectedEntity.data.temperature}°C</p>}
              {selectedEntity.data.smoke_density !== undefined && <p><span className="text-slate-500">Smoke:</span> {Math.round(selectedEntity.data.smoke_density * 100)}%</p>}
              {selectedEntity.data.status && <p><span className="text-slate-500">Status:</span> {selectedEntity.data.status}</p>}
              {selectedEntity.data.ip && <p><span className="text-slate-500">IP Address:</span> {selectedEntity.data.ip}</p>}
            </div>

            {selectedEntity.type === 'Room' && (
              <button
                onClick={() => {
                  onTriggerFireRoom(selectedEntity.data.id);
                  setSelectedEntity(null);
                }}
                className="w-full mt-3 py-1.5 bg-red-600 hover:bg-red-500 text-white font-tech font-bold text-xs rounded transition-colors"
              >
                🔥 TRIGGER FIRE IN ROOM
              </button>
            )}
          </div>
        )}

      </div>

    </div>
  );
}
