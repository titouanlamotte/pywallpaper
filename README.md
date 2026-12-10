# netmaps

Network wallpapers: airline routes, shipping lanes, submarine cables and the
continental internet backbone, alone or mixed on one map.

    pip install -r requirements.txt
    python collect.py all        # download data, build every layer
    python wallpaper.py          # menu: pick layers to mix, then a view

## Two steps
1. **collect.py** downloads data and builds layers in `data/networks/`.
   It never draws.

       python collect.py                    show what is collected
       python collect.py cables continental collect some sources
       python collect.py all --refresh      force new downloads

2. **wallpaper.py** draws one or several layers. It never downloads, except
   for layers that were never collected, and only after asking.

       python wallpaper.py                  interactive menu
       python wallpaper.py cables           one layer
       python wallpaper.py airports maritime --view globes
       python wallpaper.py cable_full       preset: cables + continental
       python wallpaper.py all -y           every layer, collect missing ones
       python wallpaper.py maritime --no-input   never ask (scripts, cron)

   Images go to `images/<layers>[_view].png` unless `--out` is given.

## Layers
| name        | what                                   | source                          |
|-------------|----------------------------------------|---------------------------------|
| airports    | airline routes between airports        | Jonty/airline-route-data        |
| maritime    | shipping lanes between ports           | IMF PortWatch + searoute        |
| cables      | submarine cables and landing points    | TeleGeography (CC BY-NC-SA 3.0) |
| continental | internet metros and their links        | PeeringDB                       |
| coastline   | background, drawn with `--coast`       | Natural Earth                   |

Presets: `cable_full` = cables + continental, `all` = every layer.

When layers are mixed, line brightness and circle size are computed within
each layer, so a dense layer does not drown a sparse one. Each layer keeps
its own opacity and circle size (`--line-alpha` / `--max-size` override all).

## Code layout
    collect.py / wallpaper.py   entry points
    netmaps/
      network.py     layer format, shared by both sides
      geo.py         sphere geometry, shared by both sides
      collect/       data gathering: one module per source
        common.py    cached downloads, data folders, CSV export
        cli.py       collect.py
      render/        image generation
        projection.py  colours, flat map and globes
        draw.py        drawing of mixed layers
        app.py         wallpaper.py (menu, presets)

A new source is a module in `netmaps/collect/` with `NAME`, `TITLE`,
`STYLE`, `collect(opts) -> Network` (optional `add_arguments(parser)`),
registered in `netmaps/collect/__init__.py`.

## Data (`data/`, git-ignored, never pushed)
    raw/<source>/     downloads exactly as received (+ .meta: ETag, last check)
    cache/<source>/   expensive intermediate results (computed sea routes)
    networks/         built layers read by wallpaper.py
    csv/              exports: airports, ports, chokepoints, metros, links...

- Within 24 h of a check, no request is made (`--check-every HOURS`).
- After that the collector asks whether the data changed and only then
  downloads. `--offline` rebuilds layers from saved downloads only.
- "Too many requests": the collector waits and retries. If stopped, rerun it;
  the port table continues where it left off.
- Cable details are re-checked after 30 days; new cables are fetched at once.
- Calculated sea routes are kept; only new port pairs are computed.

## Views
    --view flat                      world map (default)
    --view flat --center-lon 150     Pacific-centred, America-Asia unbroken
    --view globe --center-lon -170   one globe
    --view globes                    two opposite hemispheres
    --coast / --no-coast             faint coastline (default: on with
                                     maritime or continental)
    --labels 20                      name the 20 biggest nodes
    --no-marks                       hide the chokepoint callouts

## Flows (drawing settings, per layer)
Each connection is weighted by its usage:

| layer       | usage of a line                                   |
|-------------|---------------------------------------------------|
| airports    | 1 per route (more with `--merge`)                 |
| maritime    | number of port-to-port routes sailing the lane    |
| cables      | number of cables (needs `--merge` to add up)      |
| continental | number of networks/IXPs using the link            |

Two settings on a 0/1-10 scale, for all layers (`N`) or one (`layer=N`):

    --merge 0-10      0 = draw every route where it is. 1-10 = routes closer
                      than a grid cell (0.1 deg at 1, 2 deg at 10) are
                      merged into one corridor, and its usage is the sum.
                      Low = faithful to where ships sail; high = bold
                      "metro map" corridors.
    --thickness 1-10  1 = same width for every line; 10 = the busiest
                      corridors are very thick. Brightness follows usage too.

Defaults: maritime merge 3 / thickness 6, cables merge 2, others 0 / 5.

    python wallpaper.py maritime --merge 5 --thickness 9
    python wallpaper.py all --merge maritime=4 cables=3 --thickness airports=2

The menu asks for them too ("Tune how flows are drawn?").

## Collection options
    maritime    --avoid suez babalmandab   what-if: reroute around closed passages
                --max-routes 0             route every port pair (slow)
    cables      --planned                  include cables not built yet
    continental --min-links 3              hide links used by fewer networks

These change the stored layer, e.g.
`python collect.py maritime --avoid suez` then `python wallpaper.py maritime`.

## Limits
- Shipping routes are modelled shortest sea paths (searoute), not ship tracks.
  searoute states it is not for navigation.
- Port pairs: IMF PortWatch table last edited February 2023.
- Chokepoint numbers = routed port pairs passing within a set radius
  (including pairs that start or end there). Not ship counts or cargo volume.
- Circle size always uses all connections, even if --max-routes limits lines.
- Cable data is non-commercial (CC BY-NC-SA 3.0).
- Continental links are inferred from where networks are present (PeeringDB):
  every network or IXP in several metros of one continent links them along
  its minimum spanning tree; line weight = networks/IXPs using the link.
  Drawn as great circles: not fibre routes, not capacity. Continents follow
  PeeringDB regions, so a few links (e.g. Japan-Korea) are really submarine.
