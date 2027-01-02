# geo-sampling: randomly sample locations on streets

[![CI](https://github.com/geosensing/geo-sampling/actions/workflows/ci.yml/badge.svg)](https://github.com/geosensing/geo-sampling/actions/workflows/ci.yml)
[![PyPI version](https://img.shields.io/pypi/v/geo_sampling.svg?maxAge=3600)](https://pypi.python.org/pypi/geo_sampling)
[![Documentation](https://img.shields.io/badge/docs-GitHub%20Pages-blue)](https://geosensing.github.io/geo-sampling/)
[![Downloads](https://pepy.tech/badge/geo-sampling)](https://pepy.tech/project/geo-sampling)

Say you want to learn about the average number of potholes per kilometer of street in a city. Or estimate a similar such quantity. To estimate the quantity, you need to sample locations on the streets. This package helps you sample those locations. In particular, the package implements the following sampling strategy:

## Sampling Strategy

### 1. Sampling Frame
Use a local OpenStreetMap road shapefile in WGS84 longitude and latitude. Request a Shapefile extract covering the entire region at [BBBike](https://extract.bbbike.org/), enter your own email address there, and unzip the result. Keep the `.shp`, `.shx` and `.dbf` files together. You can also use `gis_osm_roads_free_1.shp` from a [Geofabrik shapefile download](https://download.geofabrik.de/). The road type filter reads `type` or, if absent, `fclass`.

```bash
export GEO_SAMPLING_ROADS=/path/to/roads.shp
geo-sampling extract "India" "NCT of Delhi" --output delhi_roads.csv
```

The Python and command-line examples below use this setting. The package still obtains the administrative boundary from GADM and clips the local roads to that boundary. It cannot detect a source file that covers only part of the region. If you replace the file during a Python session, call `get_roads(force_refresh=True)`. Automatic submission to BBBike without a local file is unverified.

### 2. Sampling Design

* For each street (or road), starting from one end of the street, we split the street into .5 km segments till we reach the end of the street. (The last segment, or if the street is shorter than .5km, the only segment, can be shorter than .5 km.)

* Get the lat/long of starting and ending points of each of the segments. And assume that the street is a straight line between the .5 km segment.

* Next, create a database of all the segments

* Sample rows from the database and produce a CSV of the sampled segments

* Plot the lat/long --- filling all the area within the segment. These shaded regions are regions for which data needs to be collected.

### 3. Data Collection
Collect data on the highlighted segments.

## Installation

### Prerequisites

The package requires Python 3.14 or higher. Install the package from PyPI:

```bash
pip install geo-sampling
```

### Development Installation

For development, install with development dependencies:

```bash
git clone https://github.com/geosensing/geo-sampling.git
cd geo-sampling
uv sync --group dev
```

#### Pre-commit Hooks

To ensure code quality, install pre-commit hooks:

```bash
uv run pre-commit install
```

This will automatically run linting, formatting, and type checking before each commit. You can also run the hooks manually:

```bash
uv run pre-commit run --all-files
```

## Quick Start

### Command Line Interface

Complete workflow in one command:

```bash
# Install the package
pip install geo-sampling

# Sample 100 road segments from Singapore
geo-sampling workflow "Singapore" "Central" \
    --sample-size 100 \
    --output singapore_sample.csv \
    --plot
```

### Python API

```python
import geo_sampling as gs

# Quick sampling for research
sample = gs.sample_roads_for_region("Singapore", "Central", n=100, strategy="random")

# Plot and save
gs.plot_road_segments(sample, title="Singapore Sample")
sampler = gs.RoadSampler(sample)
sampler.save_csv(sample, "singapore_sample.csv")
```

Each sampled segment records `inclusion_prob`, the probability that the draw
included it: `n / N` for a random sample and `n_h / N_h` within stratum `h` for
a stratified one. Its inverse is the design weight to use in estimation. The
CSV also carries `stratum` and `length_m`, the segment's length along the road.

## Documentation

📖 **[Complete Documentation](https://geosensing.github.io/geo-sampling/)** - Comprehensive guides and examples

🚀 **[Quick Start Guide](https://geosensing.github.io/geo-sampling/quickstart.html)** - Get up and running in 5 minutes

🐍 **[Python API Examples](https://geosensing.github.io/geo-sampling/examples/python-api.html)** - Complete code examples with real data

💻 **[CLI Usage Guide](https://geosensing.github.io/geo-sampling/examples/cli-usage.html)** - Command-line interface examples

📁 **[Generate sample CSV files and plots](examples/generate_sample_outputs.py)**

<!-- adjacent:start -->

## 🔗 Adjacent Repositories

- [geosensing/streetsense](https://github.com/geosensing/streetsense) — Street Sense: Learning from Google Street View
- [geosensing/autosense](https://github.com/geosensing/autosense) — Assess street conditions at scale from sampled OpenStreetMap locations, Street View images and Cloud Vision
- [geosensing/geoestimate](https://github.com/geosensing/geoestimate) — Design-aware means, totals and ratios with standard errors for spatial field samples
- [geosensing/allocator](https://github.com/geosensing/allocator) — Plan field visits in Python: divide locations into balanced zones, find short routes, and assign them to workers
- [geosensing/streetaqi](https://github.com/geosensing/streetaqi) — Street level measurements of AQI

_Powered by [Adjacent](https://github.com/gojiplus/adjacent)_

<!-- adjacent:end -->

## Authors

Suriyan Laohaprapanon and Gaurav Sood

## License

Scripts are released under the [MIT License](LICENSE).
