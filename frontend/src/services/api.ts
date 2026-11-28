import {
  ModelRanking,
  ModelSummary,
  OverviewResponse,
  PortfolioSummary,
  PositionSummary,
  TradeSummary,
  NewsItemSummary,
  LLMDecisionLogSummary,
  SnapshotSummary,
  MarketSoundtrack,
  SchedulerStatusResponse,
} from '../types';

const API_BASE = '/api';

export const api = {
  async getRankings(): Promise<ModelRanking[]> {
    const res = await fetch(`${API_BASE}/rankings`);
    if (!res.ok) throw new Error(`Failed to load rankings: ${res.statusText}`);
    return res.json();
  },

  async getModels(selectedOnly = true): Promise<ModelSummary[]> {
    const res = await fetch(`${API_BASE}/models?selected_only=${selectedOnly}`);
    if (!res.ok) throw new Error(`Failed to load models: ${res.statusText}`);
    return res.json();
  },

  async getOverview(): Promise<OverviewResponse> {
    const res = await fetch(`${API_BASE}/overview`);
    if (!res.ok) throw new Error(`Failed to load overview: ${res.statusText}`);
    return res.json();
  },

  async getPortfolios(): Promise<PortfolioSummary[]> {
    const res = await fetch(`${API_BASE}/portfolios`);
    if (!res.ok) throw new Error(`Failed to load portfolios: ${res.statusText}`);
    return res.json();
  },

  async getPositions(): Promise<PositionSummary[]> {
    const res = await fetch(`${API_BASE}/positions`);
    if (!res.ok) throw new Error(`Failed to load positions: ${res.statusText}`);
    return res.json();
  },

  async getTrades(limit = 50, modelId?: string): Promise<TradeSummary[]> {
    const params = new URLSearchParams({ limit: String(limit) });
    if (modelId) params.set('model_id', modelId);
    const res = await fetch(`${API_BASE}/trades?${params.toString()}`);
    if (!res.ok) throw new Error(`Failed to load trades: ${res.statusText}`);
    return res.json();
  },

  async getNewsItems(limit = 40): Promise<NewsItemSummary[]> {
    const res = await fetch(`${API_BASE}/news-items?limit=${limit}`);
    if (!res.ok) throw new Error(`Failed to load news items: ${res.statusText}`);
    return res.json();
  },

  async getLLMLogs(limit = 30): Promise<LLMDecisionLogSummary[]> {
    const res = await fetch(`${API_BASE}/llm-logs?limit=${limit}`);
    if (!res.ok) throw new Error(`Failed to load LLM logs: ${res.statusText}`);
    return res.json();
  },

  async getSnapshots(limit = 3000): Promise<SnapshotSummary[]> {
    const res = await fetch(`${API_BASE}/snapshots?limit=${limit}`);
    if (!res.ok) throw new Error(`Failed to load snapshots: ${res.statusText}`);
    return res.json();
  },

  async getSchedulerStatus(): Promise<SchedulerStatusResponse> {
    const res = await fetch(`${API_BASE}/scheduler-status`);
    if (!res.ok) throw new Error(`Failed to load scheduler status: ${res.statusText}`);
    return res.json();
  },

  async getMarketSoundtracks(): Promise<MarketSoundtrack[]> {
    const res = await fetch(`${API_BASE}/market-soundtracks`);
    if (!res.ok) throw new Error(`Failed to load market soundtracks: ${res.statusText}`);
    return res.json();
  },
};
