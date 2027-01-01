# Ghana Fire Archive

This component downloads standard-processing MODIS and Suomi NPP VIIRS observations from NASA FIRMS. It checks the source files and prepares annual collections, acquisition metadata and a checksum manifest. The study pipeline uses these collections to construct monthly active-fire panels.

## Study workflow

Use the [repository instructions](../../README.md) for installation and the complete acquisition. Configure a [NASA FIRMS key](../../docs/firms.md) outside the repository. The workflow prepares a request plan, runs the downloads, checks the archive and stages the admitted files. It can also process an existing verified collection. Keep the archive manifest, annual records and source metadata together.

The request rectangle selects a broad download area. The national boundary determines inclusion. The monthly panel component then applies the district and zone assignments and the separate rules for detection counts and [fire radiative power](../../docs/frp_method.md).

## Inspect one year

For a separate acquisition check, work in `RP1_Project/rp1_firms_archive` with the project environment active. Use a fresh identifier. Review the requested dates and source products before continuing.

```bash
ghana-fire-archive preview --config configs/rp1.yaml --year 2024
ghana-fire-archive plan --config configs/rp1.yaml --year 2024 --run-id ghana-2024
```

With a valid key and network access, acquire and verify that year.

```bash
ghana-fire-archive build --config configs/rp1.yaml --year 2024 --run-id ghana-2024 &&
ghana-fire-archive verify --manifest out/runs/ghana-2024/archive-manifest.json
unset FIRMS_MAP_KEY
```

A single year is useful for checking acquisition. The study requires 24 MODIS and 13 VIIRS years. For inspection without another request, use the archive manifest.

```bash
ghana-fire-archive qa --manifest out/runs/ghana-2024/archive-manifest.json
```

## Retention and reuse

Annual source files, processing records and metadata belong with the study evidence. Raw downloads and generated records are excluded from the source release. Review data-provider attribution requirements before redistribution. For optional Earth Engine use, see [upload guidance](GEE_UPLOAD.md).

## Software licence

The following licence applies to the archive software. Preserve the original credits and terms for the geographic data and any downloaded observations.

```text
BSD 3-Clause License

Copyright (c) 2026, RP Ghana Fires contributors
All rights reserved.

Redistribution and use in source and binary forms, with or without
modification, are permitted provided that the following conditions are met:

1. Redistributions of source code must retain the above copyright notice, this
   list of conditions and the following disclaimer.

2. Redistributions in binary form must reproduce the above copyright notice,
   this list of conditions and the following disclaimer in the documentation
   and/or other materials provided with the distribution.

3. Neither the name of the copyright holder nor the names of its
   contributors may be used to endorse or promote products derived from
   this software without specific prior written permission.

THIS SOFTWARE IS PROVIDED BY THE COPYRIGHT HOLDERS AND CONTRIBUTORS "AS IS"
AND ANY EXPRESS OR IMPLIED WARRANTIES, INCLUDING, BUT NOT LIMITED TO, THE
IMPLIED WARRANTIES OF MERCHANTABILITY AND FITNESS FOR A PARTICULAR PURPOSE ARE
DISCLAIMED. IN NO EVENT SHALL THE COPYRIGHT HOLDER OR CONTRIBUTORS BE LIABLE
FOR ANY DIRECT, INDIRECT, INCIDENTAL, SPECIAL, EXEMPLARY, OR CONSEQUENTIAL
DAMAGES (INCLUDING, BUT NOT LIMITED TO, PROCUREMENT OF SUBSTITUTE GOODS OR
SERVICES; LOSS OF USE, DATA, OR PROFITS; OR BUSINESS INTERRUPTION) HOWEVER
CAUSED AND ON ANY THEORY OF LIABILITY, WHETHER IN CONTRACT, STRICT LIABILITY,
OR TORT (INCLUDING NEGLIGENCE OR OTHERWISE) ARISING IN ANY WAY OUT OF THE USE
OF THIS SOFTWARE, EVEN IF ADVISED OF THE POSSIBILITY OF SUCH DAMAGE.
```
