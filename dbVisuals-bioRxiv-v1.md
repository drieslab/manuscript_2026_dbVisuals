# dbVisuals: interactive, database-backed visualization of spatial omics data

Timur Rizvanov<sup>1,2,†</sup>, Edward C. Ruiz<sup>3,†</sup>, Ruben Dries<sup>3,4,*</sup>

<sup>1</sup> Department of Computer Science, Boston University, Boston, MA, USA

<sup>2</sup> Department of Chemistry, Boston University, Boston, MA, USA

<sup>3</sup> Section of Hematology and Medical Oncology, Boston University Chobanian & Avedisian School of Medicine and Boston Medical Center, Boston, MA, USA

<sup>4</sup> Section of Computational Biomedicine, Boston University Chobanian & Avedisian School of Medicine, Boston, MA, USA

<sup>†</sup> These authors contributed equally to this work.

<sup>*</sup> Corresponding author: rdries@bu.edu

## Abstract

**Summary:** High-resolution spatial omics technologies are rapidly becoming a cornerstone of tissue-based studies. Exploring these data requires iterative selection of tissue regions, cells or transcripts, followed by examination of how each selection relates to other molecular features and sample metadata. However, the latest technologies can easily generate datasets with millions of cells and transcripts, which challenge established tools for exploratory visualization. Here, we present dbVisuals, a database-backed visualization workspace that extends the dbverse framework with linked, interactive views of biological data. It can be used as a no-code workspace in the browser or from R through an interactive viewer. We demonstrate dbVisuals on real-world Vizgen MERFISH and 10x Genomics Atera datasets. In benchmarks with 20 million synthetic points, median plot startup was 11.3-fold faster with the dbVisuals R viewer than with ggplot2.

**Availability and Implementation:** dbVisuals (v0.1.0), rDeckgl and rMosaic are available on CRAN under the MIT license. Source code: <https://github.com/dbverse-org/dbVisuals>; browser workspace: <https://dbvisuals.pages.dev>; and benchmark scripts: <https://github.com/TiRizvanov/geometry-benchmark-repro>. The spatial views require WebGL2, and Canvas and the DuckDB-Wasm views need internet access to load browser components.

**Contact:** rdries@bu.edu

**Supplementary information:** Additional benchmarks assessing the performance of dbVisuals can be found in the Supplementary Material.

**Keywords:** dbVisuals, spatial omics, interactive visualization, R, deck.gl, Mosaic, DuckDB, GeoArrow

## 1 Introduction

Spatial omics and imaging-based single-cell technologies now generate datasets with millions of spatially resolved features, often combining molecular coordinates with cell or tissue boundary polygons [1, 2]. Mature R ecosystems exist for the analysis of such data, including Giotto Suite [3, 4], Seurat [5] and the Bioconductor packages SpatialExperiment [6] and Voyager [7]. However, interactive visualization remains a practical bottleneck. Established static plotting packages such as ggplot2 [8] are well suited to producing publication figures but require complete re-rendering after each parameter change, which quickly becomes prohibitively slow for exploratory analysis of high-resolution spatial omics datasets.

Dedicated visualization tools, including Vitessce [9], TissUUmaps [10], napari-spatialdata for SpatialData objects [11] and Celldega [12], render high-resolution spatial data efficiently, but their development is mainly focused on Python or the web. Within R, mapdeck [13] and deckgl [14] expose deck.gl but serialize data frames into the page, while lonboard [15] has already demonstrated in Python that binary GeoArrow transfer makes deck.gl practical at millions of spatial features.

Here, we aim to close this gap by giving R users a direct route to linked, interactive visualization of biological data from analytical databases, tabular data files, and R data frames. dbVisuals extends the dbverse framework [16]. It queries DuckDB [17] and transfers the results in Apache Arrow Inter-Process Communication (IPC) format to the browser for GPU-accelerated rendering where supported. We show how dbVisuals operates on real-world spatial omics datasets represented through GiottoDB [18] and measure its performance in benchmarks with synthetic datasets.

## 2 Implementation

### 2.1 Interfaces

dbVisuals provides two complementary interfaces: Canvas, a no-code workspace in the browser, and the R viewer, an interactive widget built with R code (Fig. 1a). Both combine deck.gl [19], which draws high-resolution spatial maps on the GPU, with Mosaic [20], which draws statistical charts and links the selections made in different views.

Canvas is built with React via SQLRooms. Users can import a DuckDB database or tabular files in formats such as Parquet, Arrow, CSV, TSV or JSON, and construct a variety of linked visualizations (Fig. 1b). Canvas can run standalone in the browser, where queries are executed by DuckDB-Wasm [21], the browser version of DuckDB. It can also be launched from R with `launchBrowser()` on a DuckDB database file, in which case a background R process executes the queries with native DuckDB.

The R viewer is created with the function `mosaic_gl()`. It combines deck.gl maps and Mosaic charts in one htmlwidget [22]. All views in the widget share one DuckDB-Wasm database and one selection, so a selection made in a map also filters the charts, and vice versa.

Two companion R packages, rDeckgl [23] and rMosaic [24], provide the two types of views separately, for users who need only maps or only charts. rDeckgl wraps deck.gl for GPU-accelerated rendering of points, polygons and multilayer spatial scenes, including GeoArrow geometry [25, 26]. rMosaic creates linked charts with Mosaic. It can either query DuckDB in R through Shiny [27] or use DuckDB-Wasm in the browser, which makes it easier to share charts with collaborators who do not use R. Both packages produce htmlwidgets that can be rendered in the RStudio Viewer, R Markdown, Quarto documents and Shiny apps.

### 2.2 Data path and linked selection

In the R viewer, data move from the database to the screen in three steps. First, the result of the user’s query is streamed from DuckDB into an Apache Arrow IPC file, or into a Parquet file if Arrow export is not available. By default, the rows are therefore never loaded into R as a data frame. Second, this file is either embedded in the widget or stored next to it and fetched by the web page. Third, the page loads the file into DuckDB-Wasm, and the point coordinates and colors are passed to deck.gl as binary arrays for GPU-accelerated rendering.

Selections are handled in the browser. When a user brushes a region, the selection becomes a filter condition that Mosaic shares with all linked views, and each view queries DuckDB-Wasm again with this condition. For point maps, the query typically returns one byte per point that states whether the point is selected. The map then makes all other points transparent. The coordinates are not reloaded, and R does not redraw the map.

The companion packages can use the same route. rDeckgl and the DuckDB-Wasm backend of rMosaic also accept Arrow IPC files exported by DuckDB. By default, however, rDeckgl loads query results into R and writes them into the page as JSON text, which is much slower for large tables (Section 4.1).

**[Figure 1.](https://www.biorxiv.org/content/10.64898/2026.12.30.777593v1.full.pdf#page=3)** Overview of dbVisuals, example applications and benchmarks. a) Input data, the two dbVisuals interfaces, and the visualization libraries and companion packages. b) Canvas with a linked spatial map and histogram of Vizgen MERFISH transcripts. Selected transcripts are gold in the map and blue in the histogram. c) 10x Genomics Atera breast cancer section in the R viewer at three magnifications. Red boxes mark the enlarged areas. d) Startup time (left) and peak memory (right) of the R workflows. Points show medians and bands show interquartile ranges.

## 3 Application to spatial omics data

We applied dbVisuals to two spatial omics datasets represented through GiottoDB. First, we used Canvas, running standalone on DuckDB-Wasm, to link a deck.gl spatial map and a Mosaic histogram of transcript coordinates. The transcripts are from four genes in the Vizgen MERFISH mini dataset of GiottoData, subsampled to 3,500 points for legibility. Brushing a region of the map highlighted 475 transcripts in both views (Fig. 1b).

Next, we used the R viewer to render the 10x Genomics Atera FFPE Human Breast Cancer preview dataset [28] directly from its GiottoDB database (Fig. 1c). The whole-tissue view shows 170,057 cell polygons (4.2 million vertices) and their centroids. Cell colors show the number of transcripts per cell on a log₁₀ scale, clipped at the 2nd and 98th percentiles, and summarize 501 million cell-assigned gene transcripts with quality scores of at least 20. The magnified views also show individual transcripts. For these views, only the 164,794 transcripts in and around the enlarged region were loaded.

## 4 Performance

All benchmarks used synthetic data and were run on one laptop with an Apple M4 processor and 16 GB of memory. Interactive plots were drawn with GPU rendering in headless Chromium, a browser controlled by a script. The benchmarks cover the R workflows, not Canvas.

### 4.1 Startup and memory

We compared six ways to draw the same scatterplot from a DuckDB table in R. ggplot2 saves a static PNG image. The other five are interactive and open in the browser: plotly with WebGL [29]; vitessceR, the R widget of Vitessce, with CSV files; rDeckgl with JSON; rDeckgl with Arrow files; and the dbVisuals R viewer, which also uses Arrow files.

The synthetic tables contained between 1,000 and 20 million points. The x and y coordinates were drawn at random from a standard normal distribution, and all points had the same color. The tables therefore match large transcript datasets in size, but not in spatial structure.

Startup time is the time a user waits for the plot. We measured it as the sum of three steps: building the plot in R, including reading the data from DuckDB; saving it to disk; and, for the interactive workflows, loading the saved plot in a new browser page until the points were drawn. Starting R and opening the database were not counted. Each measurement was repeated five times per table size, each time in a new R process (Supplementary Section S2). In separate runs with at least 1 million points, we recorded peak memory as the highest combined memory use of R and the browser at any one time (three replicates per size, without vitessceR; Supplementary Section S3).

At 1 million points, median startup was 1.68 s for ggplot2, 2.97 s for plotly, 1.53 s for vitessceR and 7.39 s for rDeckgl with JSON. With Arrow files, median startup was 0.24 s for rDeckgl and 0.97 s for the dbVisuals R viewer. At 20 million points, median startup was 28.05 s for ggplot2, 1.17 s for rDeckgl with Arrow and 2.49 s for the dbVisuals R viewer (Fig. 1d, left). plotly was tested up to 10 million points, and rDeckgl with JSON and vitessceR up to 5 million, where vitessceR took 6.13 s, including 5.89 s in the browser. ggplot2 was the fastest option for small tables, but rDeckgl with Arrow was faster from 50,000 points onward and the dbVisuals R viewer from 1 million.

Both Arrow workflows used less R memory than ggplot2 at 5 million points (Supplementary Figure S1). When browser memory was included, both used more memory than ggplot2 up to 10 million points and less at 20 million (Fig. 1d, right). rDeckgl with JSON exceeded the memory limit of 11 GiB at 10 and 20 million points, and plotly exceeded the time limit of 10 minutes at 20 million points.

### 4.2 Linked selection

We also measured how quickly linked views respond in the R viewer. A scripted brush selected a range in a histogram of x, which filtered a histogram of y and a spatial map of all points. At 20 million points, both linked views were updated with a median latency of 421 ms after the last brush movement. This excludes the first brush on each page (Supplementary Section S5).

### 4.3 Polygon geometry

Cell boundaries are stored as polygons, which can be passed to the browser in several formats. Of seven pathways tested in rDeckgl, the fastest (inline Parquet with well-known binary geometry) rendered 100,000 synthetic polygons with 32 vertices each in 2.17 s. This is comparable to a static PNG export of the same polygons with ggplot2 (2.38 s; Supplementary Section S4).

## 5 Discussion

dbVisuals brings linked, interactive visualization of large spatial omics datasets to R users. The data stay in an analytical database, and only the results of a query are sent to the browser. With Arrow-based transfer and GPU-accelerated rendering, exploration stays responsive at scales where static plotting becomes impractical, and selections pass between maps and charts without R redrawing the map.

dbVisuals is available as a no-code Canvas and as an R viewer, and its maps and charts can also be used as standalone htmlwidgets through rDeckgl and rMosaic. It thus serves both analysts who work in R and collaborators who are not familiar with R. Although developed for spatial omics within the dbverse framework, it operates on any DuckDB table and can therefore be applied to other large tabular datasets. The main trade-off is that Arrow-based transfer shifts work from R to the browser. In our benchmarks, this increased total memory use compared with ggplot2 for datasets of up to 10 million points.

## Data availability

The manuscript repository is located at <https://github.com/drieslab/manuscript_2026_dbVisuals> and contains the raw results, figure code, verification scripts and the subsampled Vizgen MERFISH coordinates. The benchmark repository can be found at <https://github.com/TiRizvanov/geometry-benchmark-repro/tree/a7f9170b7645e4ccbe003543a9b19e5f861ea8f8> and contains the scripts and environment used for the measurements. The full Vizgen MERFISH mini dataset is distributed with GiottoData. The 10x Genomics Atera dataset is public under a CC BY 4.0 license [28].

## Conflict of interest

The authors declare no competing interests.

## Funding

This work was supported by the National Human Genome Research Institute (NHGRI) 1R01HG014487 to R.D.

## Author contributions

T.R. and E.C.R. implemented the R software packages. T.R. designed and executed benchmarks, generated figures and drafted the manuscript. E.C.R. mentored development and co-designed the methodology. R.D. supervised the project, guided integration with the Giotto ecosystem and revised the manuscript.

## Acknowledgements

The authors thank members of the Dries Lab for feedback on visualization workflows and benchmark design. We also acknowledge the open-source communities behind Mosaic, deck.gl, Arrow, GeoArrow and DuckDB. The authors used AI tools, including Claude (Anthropic) and Codex (OpenAI), for code and manuscript editing and take responsibility for the final text and code.

## References

1. Dries,R. et al. (2021) Advances in spatial transcriptomic data analysis. Genome Research, 31, 1706–1718.
2. Liu,B. et al. (2022) Analysis and Visualization of Spatial Transcriptomic Data. Frontiers in Genetics, 12, 785290.
3. Dries,R. et al. (2021) Giotto: a toolbox for integrative analysis and visualization of spatial expression data. Genome Biology, 22, 78.
4. Chen,J.G. et al. (2025) Giotto Suite: a multiscale and technology-agnostic spatial multiomics analysis ecosystem. Nature Methods, 22, 2052–2064.
5. Hao,Y. et al. (2024) Dictionary learning for integrative, multimodal and scalable single-cell analysis. Nature Biotechnology, 42, 293–304.
6. Righelli,D. et al. (2022) SpatialExperiment: infrastructure for spatially-resolved transcriptomics data in R using Bioconductor. Bioinformatics, 38, 3128–3131.
7. Moses,L. et al. (2023) Voyager: exploratory single-cell genomics data analysis with geospatial statistics. bioRxiv, <https://doi.org/10.1101/2023.07.20.549945>.
8. Wickham,H. (2016) ggplot2: Elegant Graphics for Data Analysis. Springer-Verlag, New York.
9. Keller,M.S. et al. (2025) Vitessce: integrative visualization of multimodal and spatially resolved single-cell data. Nature Methods, 22, 63–67.
10. Pielawski,N. et al. (2023) TissUUmaps 3: improvements in interactive visualization, exploration, and quality assessment of large-scale spatial omics data. Heliyon, 9, e15306.
11. Marconato,L. et al. (2025) SpatialData: an open and universal data framework for spatial omics. Nature Methods, 22, 58–62.
12. Fernandez,N. et al. (2026) Celldega: integrated toolkit for visualization and analysis of spatial data. bioRxiv, <https://doi.org/10.64898/2026.08.13.744672>.
13. Cooley,D. (2025) mapdeck: Interactive Maps Using ‘Mapbox GL JS’ and ‘Deck.gl’. R package version 0.3.6. <https://CRAN.R-project.org/package=mapdeck>.
14. Kuethe,S. (2023) deckgl: An R Interface to ‘deck.gl’. R package version 0.3.0. <https://CRAN.R-project.org/package=deckgl>.
15. Barron,K. (2026) lonboard: Fast, interactive geospatial data visualization in Jupyter. Python package version 0.17.0. <https://github.com/developmentseed/lonboard>.
16. Ruiz,E.C. et al. (2026) dbverse scales spatial omics analysis with embedded analytical databases. bioRxiv, <https://doi.org/10.64898/2026.08.09.743742>.
17. Raasveldt,M. and Mühleisen,H. (2020) Data management for data science–towards embedded analytics. In: CIDR 2020.
18. Ruiz,E.C. et al. (2026) GiottoDB: Database-backed Giotto objects. R package, development branch dbvisuals, commit 8bccbf2 (version 0.0.0.9000). <https://github.com/giotto-suite/GiottoDB>.
19. vis.gl (2025) deck.gl: WebGL2 powered visualization framework. OpenJS Foundation. <https://deck.gl>.
20. Heer,J. and Moritz,D. (2024) Mosaic: An architecture for scalable & interoperable data views. IEEE Transactions on Visualization and Computer Graphics, 30, 436–446.
21. Kohn,A. et al. (2022) DuckDB-Wasm: Fast analytical processing for the web. Proceedings of the VLDB Endowment, 15, 3574–3577.
22. Vaidyanathan,R. et al. (2023) htmlwidgets: HTML Widgets for R. R package version 1.6.4. <https://CRAN.R-project.org/package=htmlwidgets>.
23. Rizvanov,T., Ruiz,E.C. and Dries,R. (2026) rDeckgl: R Bindings to ‘Deck.gl’. R package version 0.2.0. <https://CRAN.R-project.org/package=rDeckgl>.
24. Rizvanov,T., Ruiz,E.C. and Dries,R. (2026) rMosaic: R Bindings to the ‘Mosaic’ Visualization Framework. R package version 0.2.0. <https://CRAN.R-project.org/package=rMosaic>.
25. Dunnington,D., Barron,K. and Van den Bossche,J. (2025) GeoArrow: Geospatial data in Apache Arrow format. Specification version 0.2.0. <https://geoarrow.org>.
26. geoarrow/deck.gl-layers (now deck.gl-geoarrow) (2023) GeoArrow layers for deck.gl. <https://github.com/geoarrow/deck.gl-geoarrow>.
27. Chang,W. et al. (2026) shiny: Web Application Framework for R. R package version 1.13.0. <https://CRAN.R-project.org/package=shiny>.
28. 10x Genomics (2026) Preview Data: Atera In Situ Gene Expression, FFPE Human Breast Cancer. Whole transcriptome (18,028-gene) Atera preview with multimodal cell segmentation; CC BY 4.0. <https://www.10xgenomics.com/datasets/atera-wta-ffpe-human-breast-cancer>.
29. Sievert,C. (2020) Interactive Web-Based Data Visualization with R, plotly, and shiny. CRC Press.

## Supplementary Material

**dbVisuals: interactive, database-backed visualization of spatial omics data**

Timur Rizvanov, Edward C. Ruiz and Ruben Dries

### S1 Data Transport

The benchmarks used rDeckgl 0.2.0 and rMosaic 0.2.0 from CRAN and dbVisuals 0.1.0 (commit 7f6eb52).

By default, rDeckgl loads query results into R and embeds them in the page as JSON (Fig. 1d, blue dashed line). In the Arrow benchmarks (`format = "arrow"`, `data_transport = "file"`), an Arrow IPC file is instead bundled alongside the htmlwidget.

dbVisuals can link views across both deck.gl and Mosaic visualizations from a single Arrow IPC file. In the companion rMosaic R package, a user can choose to work with a DuckDB database in R (`backend = "r"`) or Wasm (`backend = "wasm"`).

### S2 Startup Benchmarks

A fresh R process was used for each size and replicate during benchmarking. Workflows shared a read-only DuckDB database with the same input data. Points were 4 pixels across except in vitessceR, which used its default size. Timing excluded process launch, database opening and network downloads. For ggplot2, timing ended at PNG export. For the interactive workflows in Fig. 1d, we included browser rendering and validated point counts (5 replicates per size).

For vitessceR, the CSV format was used instead of AnnData-Zarr.

### S3 Memory Usage

Each workflow ran in a fresh R process. DuckDB was limited to 2 GB of memory usage (3 replicates per size). We recorded peak R memory from the operating system and sampled the browser process group approximately every 50 ms (Figure S1). Runs exceeding 11 GiB memory usage or 600 seconds were stopped.

Fig. 1d shows the highest combined memory use recorded in a single sample for each run, summarized across replicates. Figure S1 shows separate process peaks, which may occur at different times.

**[Figure S1:](https://www.biorxiv.org/content/10.64898/2026.12.30.777593v1.full.pdf#page=7)** Peak memory per workflow in the R process and in the browser (medians of 3 replicates). Crosses mark runs stopped by a guard. Static export used no browser. For native mode in rMosaic we measured widget construction in R.

### S4 Polygon geometry

We drew 500 to 100,000 synthetic polygons with 32 vertices each through seven rDeckgl pathways. The time from query to a drawn browser frame was measured (20 replicates at 1280 × 720 pixels after one warm-up). Table S1 reports results at 100,000 polygons, with a static ggplot2 PNG of the same polygons (5 replicates at 1200 × 900 pixels).

**Table S1: Time to draw 100,000 polygons.**

| Path | Median (s) | Q1–Q3 (s) |
| --- | ---: | ---: |
| R-written Parquet (WKB), inline | 2.17 | 2.17–2.19 |
| Query: internal DuckDB geometry | 2.68 | 2.64–2.69 |
| Query: `ST_AsWKB` | 2.70 | 2.69–2.73 |
| ADBC: WKB | 2.81 | 2.80–2.84 |
| ADBC: Polygon2D | 2.83 | 2.82–2.85 |
| ADBC: DuckDB geometry | 2.86 | 2.86–2.87 |
| R-written Arrow IPC, inline | 3.34 | 3.32–3.41 |
| Static ggplot2 polygons (PNG) | 2.38 | 2.32–2.39 |

### S5 Linked selection

In the dbVisuals R viewer with DuckDB-Wasm, we brushed a histogram of x to filter a linked histogram of y and a deck.gl point map (Table S2).

For each size, eight brushes were drawn on each of 3 pages in headless Chromium. Timing began at the last pointer movement. We used the animation frame after the final histogram update and the end of the map draw as estimates of when each view changed. We report the median time to the later of the two updates per brush, excluding the first brush on each page.

We checked counts against each selection in DuckDB. Map counts exactly matched. Histogram counts were within the two-pixel tolerance.

**Table S2: Time for both linked views to update in dbVisuals.**

| Number of points | Median update time (ms) |
| --- | ---: |
| 100,000 | 67 |
| 1,000,000 | 67 |
| 5,000,000 | 87 |
| 20,000,000 | 421 |
