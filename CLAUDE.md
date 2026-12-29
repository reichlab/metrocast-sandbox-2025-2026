# Claude Skill File for Hubverse Modelers

This repository is a **hubverse-compliant forecasting hub** for developing and testing models that predict respiratory disease outcomes (influenza ED visits).

## Hubverse Overview

The [hubverse](https://hubverse.io/) is a framework for collaborative infectious disease forecasting. It provides standardized data formats, validation tools, and infrastructure for collecting probabilistic predictions from multiple modeling teams.

### Key Hubverse Concepts

- **Hub**: A repository that collects model outputs following hubverse standards
- **Round**: A submission period identified by a `round_id` (typically a date like `2026-01-18`)
- **Task**: A specific prediction request defined by task ID variables (target, location, horizon, etc.)
- **Model Output**: Probabilistic forecasts in standardized tabular format

## Repository Structure

```
hub-config/           # Hub configuration (source of truth)
├── admin.json        # Hub metadata, file formats, maintainer info
├── tasks.json        # Defines what predictions are requested
├── target-data.json  # Target data configuration
├── validations.yml   # Custom validation rules
└── model-metadata-schema.json  # Schema for model metadata

model-output/         # Forecast submissions (one folder per model)
└── {team}-{model}/
    └── {round_id}-{team}-{model}.csv

model-metadata/       # Model descriptions (one YAML per model)
└── {team}-{model}.yml

target-data/          # Ground truth data for evaluation
└── latest-data.csv

auxiliary-data/       # Supporting data (locations, populations)
└── locations.csv

src/                  # Model implementation code
└── {model_name}/     # Individual model directories
```

## Hub Configuration

### tasks.json Structure

The `tasks.json` file defines what forecasts are requested. Key elements:

- **rounds**: List of submission rounds with `round_id_from_variable: true` using `reference_date`
- **model_tasks**: Groups of prediction tasks with:
  - **task_ids**: Variables that identify each prediction (location, reference_date, horizon, target, target_end_date)
  - **output_type**: The format of predictions (quantile, mean, pmf, sample, cdf)
  - **target_metadata**: Information about what is being predicted

### This Hub's Tasks

This sandbox hub requests **quantile forecasts** for:
1. **ILI ED visits pct** - NYC only, horizons 0 to 3
2. **Flu ED visits pct** - 50+ locations across multiple states, horizons 0 to 3

Required quantiles: `[0.025, 0.05, 0.1, 0.25, 0.5, 0.75, 0.9, 0.95, 0.975]`

## Model Output Format

### File Naming Convention

```
{round_id}-{team_abbr}-{model_abbr}.csv
```

Example: `2026-01-18-UMass-gbqr.csv`

### Required Columns

| Column | Description | Example |
|--------|-------------|---------|
| `location` | Geographic unit ID | `boston`, `nyc`, `denver` |
| `reference_date` | Forecast origin date (Saturday) | `2026-01-18` |
| `horizon` | Weeks ahead (0 = current week) | `0`, `1`, `2`, `3` |
| `target_end_date` | Date of predicted outcome | `2026-01-25` |
| `target` | What is being predicted | `Flu ED visits pct` |
| `output_type` | Prediction format | `quantile` |
| `output_type_id` | Type-specific identifier | `0.5` (for median) |
| `value` | The prediction | `2.45` |

### Output Types

| Type | output_type_id | Value | Use Case |
|------|----------------|-------|----------|
| `quantile` | Probability (0-1) | Quantile value | Uncertainty intervals |
| `mean` | `NA` | Point estimate | Expected value |
| `median` | `NA` | Point estimate | Central tendency |
| `pmf` | Category name | Probability (0-1) | Categorical outcomes |
| `cdf` | Threshold value | Cumulative prob (0-1) | Distribution function |
| `sample` | Sample index (1-N) | Sampled value | Trajectory forecasts |

### Example Model Output

```csv
location,reference_date,horizon,target_end_date,target,output_type,output_type_id,value
boston,2026-01-18,0,2026-01-18,Flu ED visits pct,quantile,0.025,1.23
boston,2026-01-18,0,2026-01-18,Flu ED visits pct,quantile,0.5,2.45
boston,2026-01-18,0,2026-01-18,Flu ED visits pct,quantile,0.975,4.12
boston,2026-01-18,1,2026-01-25,Flu ED visits pct,quantile,0.025,1.15
```

## Model Metadata Format

Each model needs a YAML file in `model-metadata/` with:

```yaml
team_name: "Your Team Name"
team_abbr: "TeamAbbr"
model_name: "Model Full Name"
model_abbr: "model_abbr"
model_contributors:
  - name: "Contributor Name"
    email: "email@example.com"
license: "CC-BY-4.0"
designated_model: false
methods: "Brief description of modeling approach"
data_sources: "List of data sources used"
```

## Validation

### Local Validation (R)

```r
library(hubValidations)

# Validate a specific file
hubValidations::validate_submission(
  hub_path = ".",
  file_path = "model-output/UMass-gbqr/2026-01-18-UMass-gbqr.csv"
)

# Validate hub configuration
hubAdmin::validate_hub_config(hub_path = ".")
```

### CI/CD Validation

Pull requests automatically trigger validation via GitHub Actions:
- `.github/workflows/validate-submission.yaml` - Validates model outputs
- `.github/workflows/validate-config.yaml` - Validates hub configuration
- `.github/workflows/validate-target-data.yaml` - Validates target data

## Working with Hub Data

### R (hubData package)

```r
library(hubData)

# Load all model outputs
hub_con <- connect_hub(".")
forecasts <- hub_con |> collect()

# Load target data
targets <- read.csv("target-data/latest-data.csv")
```

### Python (polars/pandas)

```python
import polars as pl

# Load model output
forecasts = pl.read_csv("model-output/UMass-gbqr/2026-01-18-UMass-gbqr.csv")

# Load target data
targets = pl.read_csv("target-data/latest-data.csv")
```

## Locations

This hub uses Health Service Area (HSA) identifiers. See `auxiliary-data/locations.csv` for:
- `location`: Hub location ID (e.g., `boston`, `denver`)
- `state`, `state_abb`: State information
- `population`: Population served
- `hsa_counties`: Counties included in each HSA

## Key Dates and Timing

- **Reference dates**: Saturdays (end of epidemiological week)
- **Horizons**: 0 = current week, 1-3 = weeks ahead
- **target_end_date**: Calculated as `reference_date + (horizon * 7 days)`

## Common Tasks

### Creating a New Model

1. Create model implementation in `src/{model_name}/`
2. Add metadata file `model-metadata/{Team}-{model}.yml`
3. Generate forecasts to `model-output/{Team}-{model}/`

### Generating Forecasts

Model outputs should:
- Include all required task ID combinations from `tasks.json`
- Provide all required quantiles for quantile output types
- Use correct location IDs from `auxiliary-data/locations.csv`
- Follow file naming convention: `{reference_date}-{team}-{model}.csv`

## Hubverse Resources

- **Documentation**: https://docs.hubverse.io/
- **Schema Reference**: https://hubverse.io/en/latest/
- **R Packages**: Available via `install.packages()` from hubverse R-universe
- **Example Hubs**:
  - FluSight: https://github.com/cdcepi/FluSight-forecast-hub
  - COVID-19: https://github.com/CDCgov/covid19-forecast-hub
