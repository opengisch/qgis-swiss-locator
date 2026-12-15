# Dati dei cantoni (geodienste.ch)

Prefisso: `chd`

[geodienste.ch](https://geodienste.ch) pubblica i geodati dei cantoni nei
modelli di dati della Confederazione, gli stessi per ogni cantone: misurazione
ufficiale, piani di utilizzazione, carte dei pericoli, piani direttori, catasto
dei siti inquinati, zone di tranquillità per la fauna selvatica e una trentina
di altri. I suoi titoli sono in tedesco, francese o italiano, nella lingua del
plugin, altrimenti in tedesco: digitare `chd utilizzazione`.

La sua ricerca viene eseguita per impostazione predefinita: deselezionarlo tra
i [cataloghi locali](../configuration.md#in-the-plugin) per escluderlo.

Un set di dati ha un file per cantone e per formato: il suo risultato apre il
[pannello di filtro](swisstopo.md#a-dataset-with-many-files), che elenca i
cantoni dell'estensione. Il contorno di un file è il rettangolo attorno al suo
cantone. Non tutti i cantoni pubblicano tutti i set di dati, e alcuni forniscono
i loro solo con un login su geodienste.ch, come la misurazione ufficiale di
Lucerna o di Vaud: il loro download non riesce.

Un clic destro sul risultato scarica i file di un formato per i cantoni della
vista della mappa, senza il pannello: **Download the GeoPackage files in the
map extent**.

![I piani di utilizzazione dei cantoni attorno a Berna, in GeoPackage](../assets/screenshots/downloads-geodienste.png)

Scegliere il formato sotto **Tipo di file**:

- GeoPackage, Shapefile e CSV: l'archivio (ZIP) viene scaricato e i set di dati
  che contiene vengono aggiunti alla mappa; un CSV è una tabella, senza
  geometria. Le loro tabelle e i loro attributi sono nominati nella lingua del
  catalogo.
- INTERLIS: l'archivio contiene il trasferimento e il suo modello, e viene solo
  scaricato; aprirlo con un plugin come
  [Model Baker](https://opengisch.github.io/QgisModelBaker/). Anche i file di
  trasferimento sono elencati, uno per comune per la misurazione ufficiale.

La misurazione ufficiale di un grande cantone pesa centinaia di megabyte, oltre
un gigabyte in INTERLIS: per un comune, prendere il suo file di trasferimento.

Due set di dati vengono disegnati come sui piani quando sono aggiunti in
GeoPackage: i punti fissi (PFP2, PFA2) con i simboli della misurazione
ufficiale in Cadastra, il suo carattere, che il plugin porta con sé, e il loro
numero ingrandendo; le carte dei pericoli in rosso, blu, giallo e tratteggiato
giallo-bianco, dal più al meno esposto, sopra i contorni dell'area di
rilevamento e delle aree indicative di pericolo; le loro altre tabelle sono
disegnate senza riempimento. Gli altri set di dati mantengono lo stile che QGIS
dà loro, e le tabelle vuote di un file sono tralasciate.
