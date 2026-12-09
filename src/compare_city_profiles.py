"""Paper-inspired hourly occupancy comparison; retain differing observation definitions."""
from pathlib import Path
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import pyarrow.parquet as pq
from analyze_grid_followup import ROOT, MONTHS, common_ids


def january_type(index):
    labels = np.where(index.dayofweek < 5, 'Ordinary workday', 'Ordinary weekend')
    year, day = index.year, index.day
    labels[(year == 2023) & (day <= 2)] = 'Excluded'
    labels[(year == 2025) & (day == 1)] = 'Excluded'
    labels[(year == 2023) & np.isin(day, [28, 29])] = 'Excluded'
    labels[(year == 2025) & (day == 26)] = 'Excluded'
    labels[((year == 2023) & (day >= 21) & (day <= 27))
           | ((year == 2025) & (day >= 28))] = 'Spring Festival'
    return labels


def plot_calendar_profiles(beijing, shenzhen, output):
    fig, axes = plt.subplots(2, 3, figsize=(14, 8), sharex=True, layout='constrained')
    raw = shenzhen.copy()
    raw['rate'] = raw.raw_busy / raw.raw_capacity.replace(0, np.nan)
    types = ['Ordinary workday', 'Ordinary weekend', 'Spring Festival']
    for col, category in enumerate(types):
        for data, label, color, style in [
            (beijing.loc['2025-01'], 'Beijing 2025-01', '#24628b', '-'),
            (shenzhen.loc['2023-01'], 'Shenzhen processed', '#b65321', '-'),
            (raw.loc['2023-01'], 'Shenzhen raw valid', '#3b846b', '--'),
        ]:
            selected = data.loc[january_type(data.index) == category]
            if 'raw valid' in label:
                grouped = selected.groupby(selected.index.hour)[['raw_busy', 'raw_capacity']].sum()
                profile = grouped.raw_busy/grouped.raw_capacity
            else:
                profile = selected.groupby(selected.index.hour).rate.mean()
            axes[0, col].plot(profile.index, profile*100, label=label, color=color, linestyle=style)
            axes[1, col].plot(profile.index, profile/profile.mean(), color=color, linestyle=style)
            print(category, label, 'days',len(selected.index.normalize().unique()),
                  'mean', profile.mean(), 'peak',profile.idxmax())
        source = shenzhen.loc['2023-01']
        source = source.loc[january_type(source.index) == category]
        coverage = source.available.sum()/source.slots.sum()
        axes[0, col].set(title=f'{category}\nRaw valid coverage: {coverage:.1%}',
                         ylabel='Recorded occupancy (%)')
        axes[1, col].set(ylabel='Value / own daily mean', xlabel='Hour')
    axes[0, 0].legend(fontsize=8, frameon=False)
    for ax in axes.flat:
        ax.grid(alpha=.2)
        ax.set_xticks(range(0,24,6))
    fig.suptitle('January profiles by verified calendar type | different years and observation definitions')
    fig.supxlabel('New Year and make-up workdays excluded. Beijing Spring Festival shows Jan 28–31 only.\n'
                  'Raw-valid station composition changes with time; full holiday effects are not identified.', fontsize=9)
    fig.savefig(output/'02-calendar-type-profiles.png', dpi=180)
    plt.close(fig)


def main():
    clean = sorted((ROOT/'data/processed').glob('source_release2_clean1_*/cleaning_manifest.json'))[-1].parent
    stations = pd.read_parquet(clean/'stations_monthly_clean.parquet')
    fixed = stations.loc[stations.station_id.isin(common_ids(stations, 'station_id'))]
    capacity = fixed.loc[fixed.month.eq(MONTHS[0]), 'charging_gun_num'].sum()
    ids = set(fixed.station_id)
    edges = pd.date_range('2025-01-01', '2025-08-02', freq='h')
    epoch = edges[0].value
    unit = 3_600_000_000_000
    partial, difference = np.zeros(len(edges)), np.zeros(len(edges)+1)
    for month in MONTHS:
        for batch in pq.ParquetFile(clean/f'orders_{month}_clean.parquet').iter_batches(
            columns=['station_id', 'charge_start_time', 'charge_end_time'], batch_size=250000):
            d = batch.to_pandas()
            d = d.loc[d.station_id.isin(ids)]
            a = (d.charge_start_time.astype('int64').to_numpy()-epoch)/unit
            b = (d.charge_end_time.astype('int64').to_numpy()-epoch)/unit
            lo, hi = np.floor(a).astype(int), np.floor(b).astype(int)
            same = lo == hi
            np.add.at(partial, lo[same], b[same]-a[same])
            np.add.at(partial, lo[~same], lo[~same]+1-a[~same])
            np.add.at(partial, hi[~same], b[~same]-hi[~same])
            np.add.at(difference, lo[~same]+1, 1)
            np.add.at(difference, hi[~same], -1)
    occupancy = (partial+np.cumsum(difference[:-1]))/capacity
    bj = pd.DataFrame({'rate': occupancy}, index=edges)
    sz = pd.read_parquet(ROOT/'data/processed/urbanev_audit/pooled_snapshots.parquet')
    sz['rate'] = sz.busy/sz.capacity
    fig, axes = plt.subplots(1, 2, figsize=(12, 5), layout='constrained')
    for data, months, city in [(bj, MONTHS, 'Beijing'), (sz, ['2023-01'], 'Shenzhen')]:
        for month in months:
            selected = data.loc[month]
            profile = selected.groupby(selected.index.hour).rate.mean()
            label = f'{city} {month}'
            axes[0].plot(profile.index, profile*100, label=label)
            axes[1].plot(profile.index, profile/profile.mean(), label=label)
            print(label, 'mean',profile.mean(), 'peak hour',profile.idxmax())
    axes[0].set(ylabel='Recorded occupancy / capacity (%)', title='Different observation definitions retained')
    axes[1].set(ylabel='Hourly value / own daily mean', title='Relative daily shape')
    for ax in axes:
        ax.set(xlabel='Hour', xticks=range(0,24,3))
        ax.grid(alpha=.2)
        ax.legend(fontsize=8, frameon=False)
    fig.suptitle('Exploratory city profiles | all calendar days')
    fig.supxlabel('Beijing: observed interval overlap; static common-station guns. Shenzhen: processed busy snapshots / piles.\n'
                  'Different years, seasons, sampling and filling; not a city performance ranking.', fontsize=9)
    output = ROOT/'reports/figures/city_comparison'
    output.mkdir(parents=True, exist_ok=True)
    fig.savefig(output/'01-hourly-shapes.png', dpi=180)
    plt.close(fig)
    source = ROOT/'data/processed/urbanev_audit/coverage_snapshots.parquet'
    if source.exists():
        coverage = pd.read_parquet(source)
        coverage['rate'] = coverage.busy/coverage.capacity
        plot_calendar_profiles(bj, coverage, output)


if __name__ == '__main__':
    main()
