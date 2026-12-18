#!/usr/bin/env python3
"""M1: article length by recorded event decade, using normalized JSONL records (no Solr required)."""
import argparse
import csv
import json
import re
from collections import defaultdict
from pathlib import Path

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np


# Infobox date strings are less structured; accept explicit four-digit years.
INFOBOX_YEAR = re.compile(r"(?<!\d)([12]\d{3})(?!\d)")
WIKIDATA_YEAR = re.compile(r"^([+-]?\d+)-")


def years(statements):
    found = set()
    for statement in statements or []:
        value = statement.get('value')
        if isinstance(value, dict) and 'time' in value:
            # Wikidata precision 9 means year; 10 and 11 are month and day.
            if value.get('precision', 9) < 9:
                continue
            match = WIKIDATA_YEAR.match(value['time'])
            if match:
                found.add(int(match.group(1)))
        elif statement.get('source') == 'wikipedia_infobox':
            date_text = statement.get('text') or statement.get('raw') or ''
            found.update(int(year) for year in INFOBOX_YEAR.findall(date_text))
    return found


def recorded_year(doc):
    """Use a single event year, or a single start year if no event year is usable."""
    metadata = doc.get('metadata') or {}
    event = years(metadata.get('date'))
    if event:
        return next(iter(event)) if len(event) == 1 else None
    start = years(metadata.get('start_date'))
    return next(iter(start)) if len(start) == 1 else None


def documents(input_path):
    with input_path.open(encoding='utf-8') as stream:
        for number, line in enumerate(stream, 1):
            if line.strip():
                try:
                    yield json.loads(line)
                except json.JSONDecodeError as exc:
                    raise ValueError(f'Invalid JSON in {input_path}, line {number}') from exc


def collect(docs):
    groups = defaultdict(list)
    excluded = 0
    for doc in docs:
        year = recorded_year(doc)
        article = doc.get('text') or ''
        if not isinstance(article, str):
            raise ValueError(f"Expected a normalized text string for page {doc.get('page_id')}")
        words = len(article.split())
        if year is None or words == 0:
            excluded += 1
            continue
        # Match M1's treatment of pre-1900 dates as a single category.
        decade = year // 10 * 10 if year >= 1900 else 1899
        groups[decade].append(words)
    return dict(sorted(groups.items())), excluded


def label(decade):
    return '<1900' if decade == 1899 else str(decade)


def save(groups, output):
    output.parent.mkdir(parents=True, exist_ok=True)
    csv_path = output.with_suffix('.csv')
    with csv_path.open('w', newline='', encoding='utf-8') as stream:
        writer = csv.writer(stream)
        writer.writerow(['event_decade', 'n_articles', 'mean_words', 'median_words', 'q1_words', 'q3_words'])
        for decade, lengths in groups.items():
            mean = np.mean(lengths)
            q1, median, q3 = np.percentile(lengths, [25, 50, 75])
            writer.writerow([label(decade), len(lengths), f'{mean:.2f}', f'{median:.2f}', f'{q1:.2f}', f'{q3:.2f}'])
            print(f'{label(decade):>6}: n={len(lengths):>5}, median={median:>7.1f}, mean={mean:>7.1f}, IQR=[{q1:.1f}, {q3:.1f}]')

    fig, ax = plt.subplots(figsize=(6.3, 3.0))
    bp = ax.boxplot(list(groups.values()), patch_artist=True, widths=0.64,
                    medianprops={'color': '#172b35', 'linewidth': 1.2},
                    flierprops={'marker': '.', 'markersize': 2, 'alpha': 0.18,
                                'markeredgecolor': '#356b80'})
    for box in bp['boxes']:
        box.set(facecolor='#a3cad4', edgecolor='#356b80')
    ax.set_xticks(range(1, len(groups) + 1))
    ax.set_xticklabels([f'{label(d)}\n({len(v)})' for d, v in groups.items()], fontsize=8, rotation=45, ha='right')
    ax.set_yscale('log')
    ax.set_ylabel('Words per article (log scale)')
    ax.set_xlabel('Recorded event decade (article count)')
    ax.grid(axis='y', alpha=.22)
    ax.spines[['top', 'right']].set_visible(False)
    fig.tight_layout()
    fig.savefig(output, bbox_inches='tight')
    plt.close(fig)
    print(f'\nSaved {output} and {csv_path}')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--input', type=Path, default=Path('data/final.jsonl'))
    parser.add_argument('--output', type=Path, default=Path('figures/words_by_decade.pdf'))
    args = parser.parse_args()
    groups, excluded = collect(documents(args.input))
    if not groups:
        raise SystemExit('No articles with a usable year and stored text were found.')
    usable = sum(map(len, groups.values()))
    total = usable + excluded
    print(f'Total articles: {total:,}; usable dated articles: {usable:,} ({100 * usable / total:.1f}%); excluded: {excluded:,}\n')
    save(groups, args.output)


if __name__ == '__main__':
    main()
