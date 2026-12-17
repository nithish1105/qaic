# Data source and GIS integration register

The current bundled data are synthetic demonstration records, not official AP statistics. They are labelled in the user interface, API response, export metadata, and seeded PostGIS rows.

| Dataset | Candidate source | Integration status | Conditions before use |
| --- | --- | --- | --- |
| AP district, mandal, village boundaries | [APSAC OGC services](https://apsac.ap.gov.in/?page_id=1075) and [APSAC APSSDI WMS](https://apsac.ap.gov.in/?page_id=6966) | Configurable WMS overlay only; no boundary layer is bundled | Confirm current service endpoint, layer name, availability, licence, date, code system, and boundary version with APSAC. Use WFS/approved downloads for PostGIS import and validate hierarchy. |
| Village boundary database | [Survey of India village boundary database](https://surveyofindia.gov.in/pages/village-boundary-data-base-of-entire-india) | Identified; not downloaded or loaded | Obtain current AP files through the official portal, check licence and terms, reconcile identifiers and administrative version with APSAC/ORGI. |
| Reservoir, river, canal operations | Relevant AP water resources / irrigation authorities | No operational feed connected | Agree data owner, measurement units, temporal frequency, reservoir rule curves, downstream obligations, and access approval. |
| Weather / rainfall | IMD and approved state automatic weather stations | No live API connected | Confirm data service access, station metadata, quality flags, licence, and daily/monthly time basis. |
| Groundwater | Central Ground Water Board and approved piezometer/DWLR telemetry | Demo observations only | Validate location, datum, aquifer, sensor calibration, sample cadence, and observation permissions. Recharge requires a calibrated model and cannot be inferred from a single level reading. |
| Crops and cultivated area | Andhra Pradesh Agriculture Department / approved remote sensing products | Configurable FAO-56 crop coefficients; no official area feed | Confirm crop calendar, variety, stage windows, local coefficient calibration, area source, and season. |

## Map configuration

`NEXT_PUBLIC_APSAC_WMS_URL` and `NEXT_PUBLIC_APSAC_WMS_LAYER` configure an optional raster WMS overlay. APSAC's public pages advertise OGC WMS/WFS and administrative village, mandal, and district layers, but service layer identifiers can change; the integration deliberately does not guess a layer name. Do not put an authenticated service key in a `NEXT_PUBLIC_*` variable. A production vector importer should record source URL, retrieval timestamp, CRS, units, licence, geographic coverage, row counts, missing values, and validation status for each batch.

The default demonstration map uses a local MapLibre background and the synthetic network overlay, so it does not depend on a third-party demo style or glyph server. Set `NEXT_PUBLIC_MAP_STYLE` to an approved basemap style when one is configured; the version-matched MapLibre worker is copied to the same-origin public assets at dev/build time.

## Crop-water inputs

Reference evapotranspiration uses daily FAO-56 Penman–Monteith inputs. The current effective-rainfall helper uses the FAO training manual's monthly empirical estimate. Replace or calibrate it with local weather and a root-zone water balance where those data are available. Crop-stage coefficients are administrator-configurable and audited; defaults are demonstration values, not locally calibrated. Add the approved source reference, version, and crop calendar before use.
