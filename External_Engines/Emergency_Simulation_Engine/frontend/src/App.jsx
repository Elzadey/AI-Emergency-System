import React, { useState, useEffect, useRef } from 'react';
import Header from './components/Header';
import MetricsOverview from './components/MetricsOverview';
import DigitalTwinMap from './components/DigitalTwinMap';
import FireAlertsDrawer from './components/FireAlertsDrawer';
import SensorTelemetryMatrix from './components/SensorTelemetryMatrix';
import TerminalLogFeed from './components/TerminalLogFeed';
import ControlPanel from './components/ControlPanel';

const API_BASE = 'http://localhost:8000/api';

export default function App() {
  const [telemetry, setTelemetry] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [audioEnabled, setAudioEnabled] = useState(false);
  const audioContextRef = useRef(null);

  // Poll Telemetry Data
  const fetchTelemetry = async () => {
    try {
      const res = await fetch(`${API_BASE}/telemetry`);
      if (!res.ok) throw new Error(`HTTP error! Status: ${res.status}`);
      const data = await res.json();
      setTelemetry(data);
      setLoading(false);
      setError(null);
    } catch (err) {
      console.warn("Backend API polling warning:", err);
      setError("Connecting to Honeywell Backend Server (localhost:8000)...");
    }
  };

  useEffect(() => {
    fetchTelemetry();
    const interval = setInterval(fetchTelemetry, 1000);
    return () => clearInterval(interval);
  }, []);

  // Web Audio Alarm Synthesizer for Emergency Alerts
  useEffect(() => {
    if (audioEnabled && telemetry?.fires && telemetry.fires.length > 0) {
      try {
        if (!audioContextRef.current) {
          audioContextRef.current = new (window.AudioContext || window.webkitAudioContext)();
        }
        const ctx = audioContextRef.current;
        if (ctx.state === 'suspended') ctx.resume();

        const osc = ctx.createOscillator();
        const gain = ctx.createGain();
        osc.type = 'sawtooth';
        osc.frequency.setValueAtTime(880, ctx.currentTime);
        osc.frequency.exponentialRampToValueAtTime(440, ctx.currentTime + 0.5);

        gain.gain.setValueAtTime(0.1, ctx.currentTime);
        gain.gain.exponentialRampToValueAtTime(0.01, ctx.currentTime + 0.5);

        osc.connect(gain);
        gain.connect(ctx.destination);
        osc.start();
        osc.stop(ctx.currentTime + 0.5);
      } catch (e) {
        console.error(e);
      }
    }
  }, [telemetry?.fires, audioEnabled]);

  // Actions
  const handleTriggerFire = async (roomId, pos) => {
    try {
      await fetch(`${API_BASE}/trigger_fire`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ room_id: roomId, pos: pos })
      });
      fetchTelemetry();
    } catch (e) {
      console.error("Failed to trigger fire:", e);
    }
  };

  const handleEvacuate = async () => {
    try {
      await fetch(`${API_BASE}/trigger_evacuation`, { method: 'POST' });
      fetchTelemetry();
    } catch (e) {
      console.error("Failed to trigger evacuation:", e);
    }
  };

  const handleReset = async () => {
    try {
      await fetch(`${API_BASE}/reset`, { method: 'POST' });
      fetchTelemetry();
    } catch (e) {
      console.error("Failed to reset:", e);
    }
  };

  const toggleAudio = () => {
    setAudioEnabled(!audioEnabled);
  };

  const stats = telemetry?.stats || {};
  const rooms = telemetry?.rooms || [];
  const sensors = telemetry?.sensors || [];
  const esp32Nodes = telemetry?.esp32_nodes || [];
  const fires = telemetry?.fires || [];
  const ledStrips = telemetry?.led_strips || [];
  const exits = telemetry?.exits || [];
  const logs = telemetry?.logs || [];
  const emergencyMode = telemetry?.emergency_mode || false;
  const firebaseConnected = telemetry?.firebase_connected || false;

  return (
    <div className="min-h-screen bg-[#050811] text-slate-100 flex flex-col font-sans">
      
      {/* Top Header */}
      <Header 
        emergencyMode={emergencyMode}
        firebaseConnected={firebaseConnected}
        onReset={handleReset}
        audioEnabled={audioEnabled}
        toggleAudio={toggleAudio}
        activeFiresCount={fires.length}
      />

      {/* Main Command Center Workspace */}
      <main className="flex-1 max-w-[1800px] w-full mx-auto px-4 py-4 space-y-4">
        
        {/* Error Notification if backend is connecting */}
        {error && (
          <div className="bg-amber-950/80 border border-amber-500/50 text-amber-300 px-4 py-2 rounded-xl text-xs font-tech flex items-center justify-between animate-pulse">
            <span>⚠️ {error}</span>
            <span className="font-mono-code text-[10px]">RETRYING...</span>
          </div>
        )}

        {/* Urgent Fire Incident Banner */}
        <FireAlertsDrawer 
          fires={fires}
          rooms={rooms}
          onEvacuate={handleEvacuate}
          onReset={handleReset}
        />

        {/* Key Operational KPI Cards */}
        <MetricsOverview 
          stats={stats}
          emergencyMode={emergencyMode}
        />

        {/* 2D Digital Twin Visualizer & Controls Grid */}
        <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
          
          {/* Main Floorplan & LED Guidance Visualizer (2 Cols on Large Screens) */}
          <div className="lg:col-span-2">
            <DigitalTwinMap 
              rooms={rooms}
              sensors={sensors}
              esp32Nodes={esp32Nodes}
              fires={fires}
              ledStrips={ledStrips}
              exits={exits}
              onTriggerFireRoom={handleTriggerFire}
            />
          </div>

          {/* Side Controls & Simulation Actions */}
          <div className="space-y-4">
            <ControlPanel 
              rooms={rooms}
              onTriggerFire={handleTriggerFire}
              onEvacuate={handleEvacuate}
              onReset={handleReset}
            />

            <TerminalLogFeed 
              logs={logs}
            />
          </div>

        </div>

        {/* Sensors & Telemetry Matrix */}
        <div>
          <SensorTelemetryMatrix 
            sensors={sensors}
            esp32Nodes={esp32Nodes}
          />
        </div>

      </main>

      {/* Footer */}
      <footer className="border-t border-slate-800/80 py-3 px-4 text-center text-xs font-mono-code text-slate-500 bg-slate-950">
        Honeywell Industrial Safety & Intelligent Guidance System • Powered by Real-Time Digital Twin Telemetry
      </footer>

    </div>
  );
}
