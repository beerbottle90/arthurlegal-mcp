#!/bin/sh
# Start de-eli (the one backend that cannot be imported), then the aggregator.
#
# The aggregator is what answers; de-eli is a local dependency of it. If de-eli
# fails, the aggregator still serves every other backend and reports the
# failure through `status` -- a missing jurisdiction is announced, never silently
# served as an empty result.
set -e

if command -v de-eli-mcp >/dev/null 2>&1; then
    echo "de-eli backend starting on 127.0.0.1:8790" >&2
    # Keep it alive: nothing else restarts a background process, and a dead de-eli
    # takes its fifteen de_ tools with it (de_norm_getir and de_gesetz_ara run in-process
    # and stay). A restarted de-eli forgets its sessions;
    # the aggregator opens a new one on the first 404 (server.py, _DeEliProxy).
    ( while :; do
          TRANSPORT=http PORT=8790 de-eli-mcp >>/tmp/de-eli.log 2>&1 || true
          echo "de-eli exited; restarting in 3 s" >&2
          sleep 3
      done ) &
    # Give it a moment to bind before the aggregator probes it.
    sleep 4
else
    echo "de-eli-mcp not installed; German law will be unavailable" >&2
    export DE_ELI_URL=off
fi

APP="$(cd "$(dirname "$0")" && pwd)"
INDEX_SRC="${INDEX_SOURCE:-/data/index}"
JURISDICTIONS="arthur-tr-hukuk-mcp nl-rechtspraak-mcp pl-sejm-mcp es-boe-mcp ie-statutebook-mcp fi-finlex-mcp"

# Seed the indexes from an attached storage bucket when one is mounted.
#
# The databases are COPIED to local disk rather than opened where they lie. A
# bucket is object storage behind a FUSE mount: SQLite would issue a byte-range
# read for every btree page it touches, and would rely on file locking that
# object storage does not honestly provide. The copy costs seconds at boot; the
# alternative costs a corrupted index that still answers queries.
seeded=0
expected=0
for j in $JURISDICTIONS; do
    expected=$((expected + 1))
    src="$INDEX_SRC/$j.db"
    # arthur-tr-hukuk-mcp 23.09.2026'ya kadar ArthurLegalTR'ydi; baked/ indeksi o adla durabilir.
    if [ ! -f "$src" ] && [ "$j" = "arthur-tr-hukuk-mcp" ] && [ -f "$INDEX_SRC/ArthurLegalTR.db" ]; then
        src="$INDEX_SRC/ArthurLegalTR.db"
    fi
    dst="$APP/$j/data/index.db"
    if [ -f "$dst" ]; then
        seeded=$((seeded + 1))
    elif [ -f "$src" ]; then
        mkdir -p "$APP/$j/data"
        if cp "$src" "$dst"; then
            seeded=$((seeded + 1))
        else
            echo "could not seed $j from $src" >&2
        fi
    fi
done
echo "indexes present: $seeded/$expected (source: $INDEX_SRC)" >&2
if [ "$seeded" -eq "$expected" ]; then
    touch "$APP/.crawled"
fi

# Crawl whatever the bucket did not supply, in the background, and vectorise it
# in the same pass (--embed). Without --embed the index would build but hold no
# vectors: semantic search would report itself "on", contribute nothing, and the
# results would quietly be keyword-only. Blocking on this would fail the
# platform health check; every search tool reports an empty index plainly in the
# meantime.
if [ ! -f "$APP/.crawled" ]; then
    (
      cd "$APP/es-boe-mcp"         && python crawl.py --max 0 --embed                         || true
      cd "$APP/ie-statutebook-mcp" && python crawl.py --from 2015 --to 2026 --embed           || true
      cd "$APP/fi-finlex-mcp"      && python crawl.py --from 2020 --to 2026 --embed           || true
      cd "$APP/pl-sejm-mcp"        && python crawl.py --from 2015 --to 2026 --embed           || true
      cd "$APP/nl-rechtspraak-mcp" && python crawl.py --from 2024-01-01 --to 2026-12-31 --embed || true
      touch "$APP/.crawled"
      echo "index crawl finished" >&2
    ) &
fi

# Index updates (ek): documents added or corrected since the baked indexes were
# built, shipped as small files next to each backend (<backend>/ek/*.jsonl.gz,
# taken from the veri/ek branch at deploy time; indeks_ek.py, README "Indexes").
# They are applied to the copied index in the background, while the server
# already answers, and BEFORE that index's missing vectors are filled: a new or
# re-texted document is then vectorised in the same pass. Applying is idempotent
# and only writes what differs; a broken file is skipped and logged, never fatal.
# No ek/ folder: nothing happens, as before.
ek_uygula() {
    [ -d "$APP/$1/ek" ] && [ -f "$APP/$1/data/index.db" ] || return 0
    python "$APP/indeks_ek.py" uygula --indeks "$APP/$1/data/index.db" --klasor "$APP/$1/ek" --ad "$1" \
        >>"/tmp/$1-ek.log" 2>&1 \
        && echo "$1 index updates applied (see /tmp/$1-ek.log)" >&2 \
        || echo "$1 index updates: a file was skipped or failed (see /tmp/$1-ek.log)" >&2
}

# Marker files: written right after each index update step, so the France build
# below starts only when every update has finished (T087: built in parallel, it
# starved the Turkish update and the live check timed out). A step with no index
# writes its marker at once.
EK_HAZIR="${EK_HAZIR:-/tmp/ek-hazir}"
rm -rf "$EK_HAZIR"
mkdir -p "$EK_HAZIR"

# The Turkish index is baked with its documents but vectorised on the machine:
# the workstation that crawls it has no Voyage key, so vectors for the
# configured model are filled here, in the background, with the platform
# secret. `embed_missing` is idempotent -- a machine that already has them
# does nothing -- and tr_semantik_ara reports semantic: off until it is done.
if [ -f "$APP/arthur-tr-hukuk-mcp/data/index.db" ]; then
    (
        ek_uygula arthur-tr-hukuk-mcp
        touch "$EK_HAZIR/tr"
        if [ -n "$EMBEDDINGS_API_KEY" ]; then
            (cd "$APP/arthur-tr-hukuk-mcp" && python crawl.py --embed-only >/tmp/tr-embed.log 2>&1         && echo "arthur-tr-hukuk-mcp vectors ready" >&2 || echo "arthur-tr-hukuk-mcp embedding failed (see /tmp/tr-embed.log)" >&2)
        fi
    ) &
else
    touch "$EK_HAZIR/tr"
fi

# The other five indexes are baked with their vectors, but a refresh run on the
# workstation (no Voyage key there) adds or rewrites documents without one. Fill
# only the missing vectors here, one index after another, in the background; an
# index that is complete costs one query. The server picks the new vectors up on
# its own (`PRAGMA data_version`), and those documents are found by keyword
# until then. Each index takes its updates first (ek_uygula above): all five
# updates, then the marker, then the vectors.
DIGER="pl-sejm-mcp ie-statutebook-mcp nl-rechtspraak-mcp fi-finlex-mcp es-boe-mcp"
(for j in $DIGER; do
    [ -f "$APP/$j/data/index.db" ] || continue
    ek_uygula "$j"
done
touch "$EK_HAZIR/diger"
for j in $DIGER; do
    [ -f "$APP/$j/data/index.db" ] || continue
    [ -n "$EMBEDDINGS_API_KEY" ] || continue
    (cd "$APP/$j" && python -c "import sys; sys.path.insert(0, '.'); from retrieval import Index; print(Index('data/index.db').embed_missing())" >"/tmp/$j-embed.log" 2>&1) \
        || echo "$j embedding failed (see /tmp/$j-embed.log)" >&2
done; echo "index updates and vectors checked" >&2) &

# France (T092, A115): the DILA open data index of the codes in force and the
# Conseil constitutionnel decisions has no baked copy. It is built here from its
# update files alone (fr-piste-mcp/ek, from the veri/ek branch), in the
# background, into a temporary file renamed into place only when every file
# applied: the fr_ tools see no index or the whole index, never half of it, and
# answer with the UYARI line until then (fr_dila.py). No vectors. A broken file
# leaves no index rather than an incomplete one.
# It waits for the markers of every index update above (at most FR_EK_BEKLEME
# seconds, 1200 by default; then it starts anyway and says so) and runs at a
# lower priority, so it never holds back the Turkish update or the server.
if [ -d "$APP/fr-piste-mcp/ek" ]; then
    (
        bekle=0
        sinir="${FR_EK_BEKLEME:-1200}"
        until [ -f "$EK_HAZIR/tr" ] && [ -f "$EK_HAZIR/diger" ]; do
            if [ "$bekle" -ge "$sinir" ]; then
                echo "fr-piste-mcp: index updates not finished after $sinir s; building the DILA index anyway" >&2
                break
            fi
            sleep 5
            bekle=$((bekle + 5))
        done
        cd "$APP/fr-piste-mcp" && nice -n 10 python fr_dila.py build --ek ek --target data/index.db >/tmp/fr-dila.log 2>&1 \
            && echo "fr-piste-mcp DILA index ready (see /tmp/fr-dila.log)" >&2 \
            || echo "fr-piste-mcp DILA index not built (see /tmp/fr-dila.log)" >&2
        touch "$EK_HAZIR/fr"
    ) &
else
    touch "$EK_HAZIR/fr"
fi

# Italy (T101, A144): the article index of the codes and core laws, built from Normattiva's open data
# collections into it-normattiva-mcp/ek (veri/ek branch). Same way as France: in the background, into a
# temporary file renamed into place when complete, after the other index updates, at a lower priority. Until
# then it_search_articles answers with the UYARI line and it_get_article still fetches live by URN.
# It also waits for the France build to end ($EK_HAZIR/fr): the two builds never run at the same time on the
# 1 GB machine (France about 30 s, Italy about 3 s and 100 MB at its peak).
if [ -d "$APP/it-normattiva-mcp/ek" ]; then
    (
        bekle=0
        sinir="${IT_EK_BEKLEME:-1200}"
        until [ -f "$EK_HAZIR/tr" ] && [ -f "$EK_HAZIR/diger" ] && [ -f "$EK_HAZIR/fr" ]; do
            if [ "$bekle" -ge "$sinir" ]; then
                echo "it-normattiva-mcp: index updates not finished after $sinir s; building the Italy index anyway" >&2
                break
            fi
            sleep 5
            bekle=$((bekle + 5))
        done
        cd "$APP/it-normattiva-mcp" && nice -n 10 python it_dizin.py build --ek ek --target data/index.db >/tmp/it-dizin.log 2>&1 \
            && echo "it-normattiva-mcp article index ready (see /tmp/it-dizin.log)" >&2 \
            || echo "it-normattiva-mcp article index not built (see /tmp/it-dizin.log)" >&2
    ) &
fi

cd "$APP"

exec python server.py
