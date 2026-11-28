import React, { useEffect, useMemo, useRef, useState } from 'react';
import { Header } from './components/Header';
import { HeroPodium } from './components/HeroPodium';
import { LeaderboardTable } from './components/LeaderboardTable';
import { PerformanceChart } from './components/PerformanceChart';
import { NewsWall } from './components/NewsWall';
import { TradeFeed } from './components/TradeFeed';
import { ModelDetailModal } from './components/ModelDetailModal';
import { MarketSoundtrackPlayer } from './components/MarketSoundtrackPlayer';
import { api } from './services/api';
import {
  ModelRanking,
  ModelSummary,
  PortfolioSummary,
  PositionSummary,
  TradeSummary,
  NewsItemSummary,
  LLMDecisionLogSummary,
  SnapshotSummary,
  MarketSoundtrack,
  SchedulerStatusResponse,
} from './types';
import { Trophy, LineChart, Newspaper, Activity } from 'lucide-react';

function App() {
  const [rankings, setRankings] = useState<ModelRanking[]>([]);
  const [models, setModels] = useState<ModelSummary[]>([]);
  const [portfolios, setPortfolios] = useState<PortfolioSummary[]>([]);
  const [positions, setPositions] = useState<PositionSummary[]>([]);
  const [trades, setTrades] = useState<TradeSummary[]>([]);
  const [newsItems, setNewsItems] = useState<NewsItemSummary[]>([]);
  const [llmLogs, setLlmLogs] = useState<LLMDecisionLogSummary[]>([]);
  const [snapshots, setSnapshots] = useState<SnapshotSummary[]>([]);
  const [soundtracks, setSoundtracks] = useState<MarketSoundtrack[]>([]);
  const [schedulerStatus, setSchedulerStatus] = useState<SchedulerStatusResponse | null>(null);
  const [selectedModel, setSelectedModel] = useState<ModelRanking | null>(null);
  const [activeTab, setActiveTab] = useState<'ranking' | 'charts' | 'news' | 'trades'>('ranking');
  const [isRefreshing, setIsRefreshing] = useState(false);
  const [lastUpdated, setLastUpdated] = useState<Date>(new Date());
  const [error, setError] = useState<string | null>(null);

  const activeTabRef = useRef(activeTab);
  activeTabRef.current = activeTab;
  const snapshotsLoadedRef = useRef(false);
  const isFetchingRef = useRef(false);

  const loadData = async (isManual = false, forceSnapshots = false) => {
    if (isFetchingRef.current && !isManual) return;
    isFetchingRef.current = true;
    if (isManual) setIsRefreshing(true);
    setError(null);
    try {
      const shouldLoadSnapshots =
        forceSnapshots ||
        isManual ||
        !snapshotsLoadedRef.current ||
        activeTabRef.current === 'charts';

      const [
        rankingsData,
        modelsData,
        portfoliosData,
        positionsData,
        tradesData,
        newsData,
        logsData,
        soundtracksData,
        schedulerData,
        snapshotsData,
      ] = await Promise.all([
        api.getRankings(),
        api.getModels(true).catch(() => []),
        api.getPortfolios(),
        api.getPositions(),
        api.getTrades(50),
        api.getNewsItems(30),
        api.getLLMLogs(30),
        api.getMarketSoundtracks().catch(() => []),
        api.getSchedulerStatus().catch(() => null),
        shouldLoadSnapshots ? api.getSnapshots(3000) : Promise.resolve(null),
      ]);

      setRankings(rankingsData);
      if (modelsData.length > 0) setModels(modelsData);
      setPortfolios(portfoliosData);
      setPositions(positionsData);
      setTrades(tradesData);
      setNewsItems(newsData);
      setLlmLogs(logsData);
      if (snapshotsData !== null) {
        setSnapshots(snapshotsData);
        snapshotsLoadedRef.current = true;
      }
      if (soundtracksData && soundtracksData.length > 0) {
        setSoundtracks(soundtracksData);
      }
      if (schedulerData) {
        setSchedulerStatus(schedulerData);
      }
      setLastUpdated(new Date());
    } catch (err: any) {
      console.error('Data fetch error:', err);
      setError(err?.message || '데이터를 불러오는 중 오류가 발생했습니다.');
    } finally {
      isFetchingRef.current = false;
      if (isManual) setIsRefreshing(false);
    }
  };

  // Sync tab and model selection from URL query parameters
  useEffect(() => {
    try {
      const params = new URLSearchParams(window.location.search);
      const tabParam = params.get('tab');
      if (tabParam && ['ranking', 'charts', 'news', 'trades'].includes(tabParam)) {
        setActiveTab(tabParam as 'ranking' | 'charts' | 'news' | 'trades');
      }
      const modelParam = params.get('model');
      if (modelParam && rankings.length > 0) {
        const found = rankings.find((r) => r.model_id === modelParam);
        if (found) setSelectedModel(found);
      }
    } catch {}
  }, [rankings]);

  const handleTabChange = (tab: 'ranking' | 'charts' | 'news' | 'trades') => {
    setActiveTab(tab);
    if (tab === 'charts' && !snapshotsLoadedRef.current) {
      loadData(false, true);
    }
    try {
      const url = new URL(window.location.href);
      url.searchParams.set('tab', tab);
      window.history.replaceState({}, '', url.toString());
    } catch {}
  };

  useEffect(() => {
    loadData(false, true);
    // Auto refresh every 60 seconds (snapshots only refreshed on charts tab or manual refresh)
    const interval = setInterval(() => {
      loadData(false, false);
    }, 60000);
    return () => clearInterval(interval);
  }, []);

  const inactiveModelIds = useMemo(() => {
    const set = new Set<string>();
    for (const m of models) {
      if (!m.api_enabled) set.add(m.model_id);
    }
    return set;
  }, [models]);

  const runningModelCount = useMemo(() => {
    if (models.length === 0) return rankings.length;
    return models.filter((m) => m.api_enabled).length;
  }, [models, rankings.length]);

  return (
    <div className="min-h-screen bg-[#080c14] text-slate-100 flex flex-col selection:bg-cyan-500/30 selection:text-cyan-200">
      {/* Top Fixed Header */}
      <Header
        onRefresh={() => loadData(true, true)}
        isRefreshing={isRefreshing}
        lastUpdated={lastUpdated}
        activeModelCount={rankings.length}
        runningModelCount={runningModelCount}
        schedulerStatus={schedulerStatus}
      />

      {/* Main Content Area */}
      <main className="flex-1 max-w-7xl w-full mx-auto px-4 lg:px-8 py-6">
        {/* Error notification banner if any */}
        {error && (
          <div className="mb-6 p-4 rounded-xl bg-rose-950/40 border border-rose-500/30 text-rose-300 text-xs flex items-center justify-between">
            <span>{error}</span>
            <button
              onClick={() => loadData(true, true)}
              className="px-2 py-1 rounded bg-rose-900/60 hover:bg-rose-800 text-white font-bold cursor-pointer"
            >
              다시 시도
            </button>
          </div>
        )}

        {/* Hero Spotlight (Top 3 Podium & Platform Stats) */}
        <HeroPodium
          rankings={rankings}
          runningModelCount={runningModelCount}
          onSelectModel={setSelectedModel}
        />

        {/* AI Daily Market Soundtrack Player */}
        {soundtracks.length > 0 && (
          <div className="mb-8">
            <MarketSoundtrackPlayer soundtracks={soundtracks} />
          </div>
        )}

        {/* Section Navigation Tabs (2x2 grid on mobile, inline flex on desktop) */}
        <div className="grid grid-cols-2 sm:flex sm:items-center gap-2 mb-6 pb-3 border-b border-slate-800/80">
          <button
            onClick={() => handleTabChange('ranking')}
            className={`flex items-center justify-center sm:justify-start gap-2 px-3 sm:px-4 py-2.5 rounded-xl text-xs font-bold transition-all cursor-pointer whitespace-nowrap ${
              activeTab === 'ranking'
                ? 'bg-gradient-to-r from-cyan-500 to-blue-600 text-white shadow-lg shadow-cyan-500/20'
                : 'text-slate-400 hover:text-white bg-slate-900/40 sm:bg-transparent hover:bg-slate-800/50'
            }`}
          >
            <Trophy className="w-4 h-4 shrink-0" />
            <span>리그 순위표</span>
          </button>

          <button
            onClick={() => handleTabChange('charts')}
            className={`flex items-center justify-center sm:justify-start gap-2 px-3 sm:px-4 py-2.5 rounded-xl text-xs font-bold transition-all cursor-pointer whitespace-nowrap ${
              activeTab === 'charts'
                ? 'bg-gradient-to-r from-cyan-500 to-blue-600 text-white shadow-lg shadow-cyan-500/20'
                : 'text-slate-400 hover:text-white bg-slate-900/40 sm:bg-transparent hover:bg-slate-800/50'
            }`}
          >
            <LineChart className="w-4 h-4 shrink-0" />
            <span>수익률 차트</span>
          </button>

          <button
            onClick={() => handleTabChange('news')}
            className={`flex items-center justify-center sm:justify-start gap-2 px-3 sm:px-4 py-2.5 rounded-xl text-xs font-bold transition-all cursor-pointer whitespace-nowrap ${
              activeTab === 'news'
                ? 'bg-gradient-to-r from-cyan-500 to-blue-600 text-white shadow-lg shadow-cyan-500/20'
                : 'text-slate-400 hover:text-white bg-slate-900/40 sm:bg-transparent hover:bg-slate-800/50'
            }`}
          >
            <Newspaper className="w-4 h-4 shrink-0" />
            <span>마켓 뉴스 ({newsItems.length})</span>
          </button>

          <button
            onClick={() => handleTabChange('trades')}
            className={`flex items-center justify-center sm:justify-start gap-2 px-3 sm:px-4 py-2.5 rounded-xl text-xs font-bold transition-all cursor-pointer whitespace-nowrap ${
              activeTab === 'trades'
                ? 'bg-gradient-to-r from-cyan-500 to-blue-600 text-white shadow-lg shadow-cyan-500/20'
                : 'text-slate-400 hover:text-white bg-slate-900/40 sm:bg-transparent hover:bg-slate-800/50'
            }`}
          >
            <Activity className="w-4 h-4 shrink-0" />
            <span>매매 & 추론 ({trades.length})</span>
          </button>
        </div>

        {/* Tab Content Display */}
        <div>
          {activeTab === 'ranking' && (
            <LeaderboardTable
              rankings={rankings}
              inactiveModelIds={inactiveModelIds}
              onSelectModel={setSelectedModel}
            />
          )}

          {activeTab === 'charts' && (
            <PerformanceChart snapshots={snapshots} rankings={rankings} />
          )}

          {activeTab === 'news' && (
            <NewsWall newsItems={newsItems} activeModelCount={rankings.length} />
          )}

          {activeTab === 'trades' && <TradeFeed trades={trades} logs={llmLogs} />}
        </div>
      </main>

      {/* Model Detail Popup Modal */}
      <ModelDetailModal
        model={selectedModel}
        portfolios={portfolios}
        positions={positions}
        trades={trades}
        onClose={() => setSelectedModel(null)}
      />

      {/* Modern Footer */}
      <footer className="border-t border-slate-900 py-6 px-4 text-center text-xs text-slate-500 mt-auto">
        <div className="max-w-7xl mx-auto flex flex-col sm:flex-row items-center justify-between gap-3">
          <div className="flex items-center gap-2">
            <span className="font-bold text-slate-400">AI Stock Arena v2.0</span>
            <span>•</span>
            <span>Autonomous Multi-Agent FinTech Benchmark</span>
          </div>
          <div>
            Powered by FastAPI • React 19 • Tailwind CSS • OpenRouter Free Models
          </div>
        </div>
      </footer>
    </div>
  );
}

export default App;
