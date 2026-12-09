"""Compare processed occupancy with the same stations' valid raw busy/idle records."""
import json
from pathlib import Path
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.ticker import PercentFormatter
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]


def main():
    root = ROOT/'data/raw/UrbanEV数据/UrbanEVDataset'
    total = pd.read_parquet(ROOT/'data/processed/urbanev_audit/pooled_snapshots.parquet')
    time = pd.DatetimeIndex(total.index)
    busy, capacity = np.zeros(len(time)), np.zeros(len(time))
    available, slots = np.zeros(len(time)), np.zeros(len(time))
    for i, file in enumerate(sorted((root/'20220901-20230228_station-processed').glob('*.csv'))):
        raw = pd.read_csv(root/'20220901-20230228_station-raw/charge_5min'/file.name,
                          usecols=['time', 'busy', 'idle'])
        if raw.time.duplicated().any():
            raise ValueError(file.name)
        raw.index = pd.to_datetime(raw.pop('time'))
        raw = raw.reindex(time)
        valid = raw[['busy', 'idle']].notna().all(axis=1) & raw.busy.ge(0) & raw.idle.ge(0)
        valid &= (raw.busy+raw.idle).gt(0)
        busy += raw.busy.where(valid, 0).to_numpy()
        capacity += (raw.busy+raw.idle).where(valid, 0).to_numpy()
        available += valid.to_numpy()
        slots += 1
        if i % 300 == 0:
            print(f'Checked {i+1} stations', flush=True)
    total['raw_busy'], total['raw_capacity'] = busy, capacity
    total['available'], total['slots'] = available, slots
    group = total.groupby([time.strftime('%Y-%m'), time.hour])[
        ['busy', 'capacity', 'raw_busy', 'raw_capacity', 'available', 'slots']].sum()
    group['processed_rate'] = group.busy/group.capacity
    group['raw_rate'] = group.raw_busy/group.raw_capacity.replace(0, np.nan)
    group['coverage'] = group.available/group.slots
    fig, axes = plt.subplots(2, 3, figsize=(12, 7), sharex=True, sharey=True, layout='constrained')
    for ax, month in zip(axes.flat, group.index.get_level_values(0).unique()):
        d = group.loc[month]
        ax.plot(d.index, d.processed_rate, label='Processed, all', color='#24628b')
        ax.plot(d.index, d.raw_rate, label='Raw, valid only', color='#b65321')
        ax.set(title=month, xlabel='Hour', ylabel='Pooled busy share')
        ax.yaxis.set_major_formatter(PercentFormatter(1))
        ax.text(.03, .04, f'Valid station-snapshots: {d.available.sum()/d.slots.sum():.1%}',
                transform=ax.transAxes, fontsize=9)
    axes[0, 0].legend(fontsize=8, frameon=False)
    fig.suptitle('UrbanEV | occupancy and raw-data coverage')
    fig.supxlabel('Valid-only samples can change with time; differences combine filling and sample composition.',
                  fontsize=9)
    out = ROOT/'reports/figures/urbanev'
    fig.savefig(out/'03-occupancy-coverage.png', dpi=180)
    plt.close(fig)
    monthly = total.groupby(time.strftime('%Y-%m'))[
        ['busy', 'capacity', 'raw_busy', 'raw_capacity', 'available', 'slots']].sum()
    result = pd.DataFrame({
        'processed': monthly.busy/monthly.capacity,
        'raw_valid': monthly.raw_busy/monthly.raw_capacity,
        'valid_station_snapshot_coverage': monthly.available/monthly.slots})
    local = ROOT/'data/processed/urbanev_audit'
    total.to_parquet(local/'coverage_snapshots.parquet')
    group.to_parquet(local/'occupancy_coverage.parquet')
    (local/'coverage_summary.json').write_text(result.to_json(orient='index', indent=2), encoding='utf-8')
    print(result.to_string(), flush=True)


if __name__ == '__main__':
    main()
