"""Paper-inspired hourly occupancy comparison; retain differing observation definitions."""
from pathlib import Path
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import pyarrow.parquet as pq
from analyze_grid_followup import ROOT, MONTHS, common_ids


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


if __name__ == '__main__':
    main()
