# Dati federali (swisstopo)

Prefisso: `chd`

Scaricare file e aggiungerli alla mappa, da quattro cataloghi di dati:

- quello del geoportale federale, [data.geo.admin.ch](https://data.geo.admin.ch),
  gestito da swisstopo: modelli altimetrici, immagini aeree, confini, carte e
  altro ancora;
- [geodienste.ch](https://geodienste.ch), i geodati di
  [tutti i cantoni](geodienste.md), nei modelli di dati della Confederazione;
- [viageo.ch](https://viageo.ch), i geodati di
  [cantoni e comuni](viageo.md);
- [geo.bs.ch](https://www.geo.bs.ch), i geodati del Cantone di
  [Basilea Città](basel-stadt.md).

Il geoportale è sempre cercato, geodienste.ch per impostazione predefinita; gli
altri una volta scelti,
al primo avvio del plugin o nella sua
[configurazione](../configuration.md#in-the-plugin).

La ricerca considera i nomi dei set di dati. Ogni catalogo elenca i suoi
risultati sotto il proprio nome, ed è una ricerca a sé nelle
[opzioni di QGIS](../configuration.md#in-the-options-of-qgis): deselezionarne uno
per escluderlo, o dargli un prefisso proprio.

## Un set di dati con pochi file

Digitare `chd swissboundaries3d`. Quando un set di dati ha pochi file, questi
vengono elencati direttamente, con il loro formato.

![I file di swissBOUNDARIES3D](../assets/screenshots/downloads-search.png)

Fare doppio clic su un file e scegliere una cartella: il file viene scaricato,
poi aggiunto alla mappa. Gli archivi (ZIP) del geoportale vengono solo
scaricati, salvo se contengono una nuvola di punti, come swissSURFACE3D fino al
2023: la nuvola di punti viene estratta accanto all'archivio e aggiunta alla
mappa. QGIS la indicizza prima di visualizzarla, il che richiede un momento.

Il download mostra il suo avanzamento nella barra dei messaggi sopra la mappa:
il file, quanti sul totale, quanto del file, e un pulsante per annullarlo.
QGIS resta utilizzabile nel frattempo.

I file che QGIS può leggere via rete, come i Cloud Optimized GeoTIFF e i Cloud
Optimized Point Cloud (COPC), sono elencati due volte: la seconda voce,
contrassegnata con *streamed*, aggiunge il file alla mappa senza scaricarlo.

## Un set di dati con molti file {#a-dataset-with-many-files}

Digitare `chd swissalti3d`. Il modello altimetrico è suddiviso in riquadri di un
chilometro quadrato, troppi per essere elencati: il risultato apre un pannello
di filtro.

![Ricerca di swissALTI3D](../assets/screenshots/downloads-filter-search.png)

Nel pannello **Swiss Locator: Filtra i file da scaricare**:

1. **Estensione**: per impostazione predefinita, i file che coprono la vista
   della mappa. Può essere anche l'estensione completa del set di dati,
   l'estensione di un layer, di una mappa di un layout di stampa o di un
   segnalibro.
2. Fare clic su **Richiedi l'elenco dei file**, poi scegliere il
   **Tipo di file**, la **Risoluzione [m]** e la **Data**. I contorni dei file
   vengono disegnati sulla mappa.
3. Scegliere i file: selezionarli o deselezionarli nell'elenco, oppure tutti
   insieme con **Seleziona tutto** o **Deseleziona tutto**. Con
   **Seleziona sulla mappa**, fare
   clic su un contorno per selezionare o deselezionare i suoi file, oppure
   trascinare un rettangolo per selezionare i file che tocca; tenere premuto
   ++ctrl++ durante il trascinamento per deselezionarli.
4. Fare clic su **Scarica**.

![I file di swissALTI3D intorno a Losanna, quelli nel lago deselezionati](../assets/screenshots/downloads-filter.png)

Senza il pannello: fare clic destro sul risultato e scegliere il formato, ad
esempio **Download the COG 0.5 m files in the map extent**. I file di quel
formato che coprono la vista della mappa vengono scaricati, solo l'ultimo
rilievo di ogni tessera. Oltre 20 file, il plugin chiede prima.

I file che QGIS legge in rete, come i GeoTIFF ottimizzati per il cloud (COG)
di swissALTI3D, possono invece essere trasmessi in streaming:
**Stream the COG 0.5 m files in the map extent** li aggiunge senza scaricarli.
I raster formano un unico layer, un raster virtuale (VRT) dei loro indirizzi:
un piccolo file, salvato in una cartella `virtual_rasters` accanto al
progetto, così che il progetto lo ritrovi, anche su un altro computer. Se il
progetto non è ancora salvato, il plugin chiede dove salvarlo. Oltre 200 file,
il plugin chiede prima. Nella
[configurazione](../configuration.md), ogni file può invece essere un layer a
sé; oltre 20 file, il plugin chiede allora prima.

Il numero di file elencati direttamente nella barra di localizzazione può essere
impostato nella [configurazione](../configuration.md).
