import React, { useMemo, useState } from 'react';
import { Search, ChevronRight, PauseCircle } from 'lucide-react';
import { ModelRanking } from '../types';
import { formatPercent, getModelBrand } from '../utils/format';

interface LeaderboardTableProps {
  rankings: ModelRanking[];
  inactiveModelIds: Set<string>;
  onSelectModel: (model: ModelRanking) => void;
}

type PeriodKey = 'all' | '1d' | '1w' | '1m';

function getPeriodReturn(item: ModelRanking, period: PeriodKey): number | null {
  if (period === '1d') return item.return_1d_pct;
  if (period === '1w') return item.return_1w_pct;
  if (period === '1m') return item.return_1m_pct;
  return item.current_return_pct;
}

function getReturnColorClass(value: number | null | undefined): string {
  if (value === null || value === undefined || value === 0) return 'text-slate-400';
  return value > 0 ? 'text-emerald-400' : 'text-rose-400';
}

export const LeaderboardTable: React.FC<LeaderboardTableProps> = ({
  rankings,
  inactiveModelIds,
  onSelectModel,
}) => {
  const [search, setSearch] = useState('');
  const [period, setPeriod] = useState<PeriodKey>('all');
  const [activeOnly, setActiveOnly] = useState(false);

  const filteredAndSorted = useMemo(() => {
    const query = search.trim().toLowerCase();
    return rankings
      .filter((m) => {
        if (activeOnly && inactiveModelIds.has(m.model_id)) return false;
        if (!query) return true;
        return (
          m.display_name.toLowerCase().includes(query) ||
          m.model_id.toLowerCase().includes(query)
        );
      })
      .sort((a, b) => {
        const retA = getPeriodReturn(a, period);
        const retB = getPeriodReturn(b, period);
        if (retA === null && retB === null) return 0;
        if (retA === null) return 1;
        if (retB === null) return -1;
        return retB - retA;
      });
  }, [rankings, search, period, activeOnly, inactiveModelIds]);

  const periodLabel =
    period === '1d'
      ? '1일 수익률'
      : period === '1w'
        ? '1주일 수익률'
        : period === '1m'
          ? '1개월 수익률'
          : '총 수익률';

  return (
    <div className="glass-panel rounded-2xl border border-slate-800 p-4 sm:p-5 shadow-xl">
      {/* Controls Bar */}
      <div className="flex flex-col lg:flex-row items-stretch lg:items-center justify-between gap-3.5 mb-5 pb-4 border-b border-slate-800">
        <div>
          <h2 className="text-lg font-bold text-white flex items-center gap-2 flex-wrap">
            <span>리그 순위표</span>
            <span className="text-xs font-semibold px-2 py-0.5 rounded-md bg-slate-800 text-slate-400">
              {filteredAndSorted.length}개 모델
            </span>
          </h2>
          <p className="text-xs text-slate-400 mt-0.5">
            동일 자본(1천만원 + $10,000)으로 경쟁 중인 LLM 에이전트들의 실시간 성과
          </p>
        </div>

        <div className="flex flex-col sm:flex-row flex-wrap items-stretch sm:items-center gap-2.5">
          {/* Active only filter */}
          {inactiveModelIds.size > 0 && (
            <button
              type="button"
              onClick={() => setActiveOnly((prev) => !prev)}
              className={`px-3 py-1.5 rounded-lg text-xs font-medium whitespace-nowrap transition-all border cursor-pointer ${
                activeOnly
                  ? 'bg-emerald-500/20 text-emerald-300 border-emerald-500/40'
                  : 'bg-slate-900 text-slate-400 border-slate-800 hover:text-white'
              }`}
            >
              가동 모델만 ({rankings.length - inactiveModelIds.size})
            </button>
          )}

          {/* Period selector */}
          <div className="flex items-center justify-between sm:justify-start bg-slate-900 border border-slate-800 rounded-lg p-1 text-xs">
            {(
              [
                { key: 'all', label: '전체' },
                { key: '1d', label: '1일' },
                { key: '1w', label: '1주일' },
                { key: '1m', label: '1개월' },
              ] as const
            ).map((btn) => (
              <button
                key={btn.key}
                type="button"
                onClick={() => setPeriod(btn.key)}
                className={`flex-1 sm:flex-initial px-2.5 sm:px-3 py-1 rounded-md font-medium whitespace-nowrap transition-all cursor-pointer ${
                  period === btn.key
                    ? 'bg-cyan-500 text-slate-950 font-bold shadow-sm'
                    : 'text-slate-400 hover:text-white'
                }`}
              >
                {btn.label}
              </button>
            ))}
          </div>

          {/* Search box */}
          <div className="relative w-full sm:w-[190px]">
            <Search className="w-4 h-4 absolute left-3 top-1/2 -translate-y-1/2 text-slate-400" />
            <input
              type="text"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="모델 검색..."
              className="w-full pl-9 pr-3 py-1.5 rounded-lg bg-slate-900/90 border border-slate-700/80 text-xs text-white placeholder-slate-500 focus:outline-none focus:border-cyan-500 transition-colors"
            />
          </div>
        </div>
      </div>

      {/* Table Rows */}
      <div className="overflow-x-auto">
        <table className="w-full text-left border-collapse">
          <thead>
            <tr className="border-b border-slate-800 text-[11px] font-bold text-slate-400 uppercase tracking-wider">
              <th className="py-3 px-2 sm:px-3 text-center w-12">순위</th>
              <th className="py-3 px-2 sm:px-4">AI 투자 모델</th>
              <th className="py-3 px-2 sm:px-4 text-right whitespace-nowrap">{periodLabel}</th>
              <th className="py-3 px-4 text-right hidden md:table-cell whitespace-nowrap">한국장 (누적)</th>
              <th className="py-3 px-4 text-right hidden md:table-cell whitespace-nowrap">미국장 (누적)</th>
              <th className="py-3 px-4 text-center hidden sm:table-cell whitespace-nowrap">매매 횟수</th>
              <th className="py-3 px-2 sm:px-4 text-right hidden sm:table-cell">상세</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-800/60">
            {filteredAndSorted.map((item, index) => {
              const brand = getModelBrand(item.model_id);
              const isInactive = inactiveModelIds.has(item.model_id);
              const rank = index + 1;
              const ret = getPeriodReturn(item, period);
              const retText = ret === null || ret === undefined ? '-' : formatPercent(ret).text;

              return (
                <tr
                  key={item.model_id}
                  onClick={() => onSelectModel(item)}
                  className={`hover:bg-slate-800/40 transition-colors cursor-pointer group ${
                    isInactive ? 'opacity-65' : ''
                  }`}
                >
                  {/* Rank Badge */}
                  <td className="py-3.5 px-2 sm:px-3 text-center">
                    {rank === 1 ? (
                      <span className="inline-flex items-center justify-center w-7 h-7 rounded-full bg-amber-500/20 text-amber-300 font-extrabold text-sm border border-amber-500/40">
                        🥇
                      </span>
                    ) : rank === 2 ? (
                      <span className="inline-flex items-center justify-center w-7 h-7 rounded-full bg-slate-400/20 text-slate-300 font-bold text-sm border border-slate-400/30">
                        🥈
                      </span>
                    ) : rank === 3 ? (
                      <span className="inline-flex items-center justify-center w-7 h-7 rounded-full bg-amber-800/20 text-amber-500 font-bold text-sm border border-amber-800/30">
                        🥉
                      </span>
                    ) : (
                      <span className="text-xs font-semibold text-slate-500 font-mono">
                        {rank}
                      </span>
                    )}
                  </td>

                  {/* Model Name & Brand Tag */}
                  <td className="py-3.5 px-2 sm:px-4 max-w-[190px] sm:max-w-none">
                    <div className="min-w-0">
                      <div className="flex items-center gap-1.5 flex-wrap">
                        <span className="text-xs sm:text-sm font-bold text-white group-hover:text-cyan-400 transition-colors truncate max-w-[160px] sm:max-w-none">
                          {item.display_name}
                        </span>
                        <span
                          className={`hidden sm:inline-block px-2 py-0.5 rounded text-[10px] font-semibold border ${brand.bgColor} ${brand.color} ${brand.borderColor}`}
                        >
                          {brand.brand}
                        </span>
                        {isInactive && (
                          <span
                            className="inline-flex items-center gap-0.5 px-1.5 py-0.5 rounded text-[10px] font-semibold bg-slate-800 text-slate-400 border border-slate-700"
                            title="5일 이상 응답 없어 자동 중단된 모델"
                          >
                            <PauseCircle className="w-2.5 h-2.5" /> 중단
                          </span>
                        )}
                      </div>
                      <div className="text-[11px] sm:text-xs text-slate-400 font-mono mt-0.5 truncate max-w-[175px] sm:max-w-xs md:max-w-md">
                        {item.model_id}
                      </div>
                    </div>
                  </td>

                  {/* Selected Period Return */}
                  <td className="py-3.5 px-2 sm:px-4 text-right whitespace-nowrap">
                    <div className={`text-sm sm:text-base font-black font-mono ${getReturnColorClass(ret)}`}>
                      {retText}
                    </div>
                  </td>

                  {/* KR Return */}
                  <td className="py-3.5 px-4 text-right hidden md:table-cell whitespace-nowrap">
                    <span className={`text-xs font-semibold font-mono ${getReturnColorClass(item.kr_return_pct)}`}>
                      {item.kr_return_pct === null ? '-' : formatPercent(item.kr_return_pct).text}
                    </span>
                  </td>

                  {/* US Return */}
                  <td className="py-3.5 px-4 text-right hidden md:table-cell whitespace-nowrap">
                    <span className={`text-xs font-semibold font-mono ${getReturnColorClass(item.us_return_pct)}`}>
                      {item.us_return_pct === null ? '-' : formatPercent(item.us_return_pct).text}
                    </span>
                  </td>

                  {/* Trades Count */}
                  <td className="py-3.5 px-4 text-center hidden sm:table-cell whitespace-nowrap">
                    <span className="px-2 py-1 rounded bg-slate-900 border border-slate-800 text-xs font-mono text-slate-300">
                      {item.trade_count} 회
                    </span>
                  </td>

                  {/* Action button */}
                  <td className="py-3.5 px-2 sm:px-4 text-right hidden sm:table-cell whitespace-nowrap">
                    <span className="inline-flex items-center gap-1 text-xs font-semibold text-cyan-400 group-hover:translate-x-1 transition-transform">
                      포트폴리오 <ChevronRight className="w-3.5 h-3.5" />
                    </span>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </div>
  );
};
