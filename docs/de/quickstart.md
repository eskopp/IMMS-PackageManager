# Schnellstart

## Voraussetzungen

- Python 3.10 oder neuer für RION und für den Betrieb von INOR ohne Docker
- Docker mit Compose für den empfohlenen Betrieb von INOR
- Linux. Andere Plattformen sind ungetestet.

## 1. INOR starten

```bash
docker compose up -d
```

Der Server lauscht nur auf `127.0.0.1:8000` (`INOR_PORT` ändert den Port). Für alles, was über die
lokale Nutzung hinausgeht, gehört ein HTTPS-Reverse-Proxy davor, siehe [docker.md](docker.md).

Den ersten Administrator anlegen. Das erste Konto ist immer ein Administrator:

```bash
printf '%s\n' 'a-long-password-of-12-or-more-characters' | \
  docker compose exec -T inor inor user create --username admin --password-stdin
```

Ohne `--password-stdin` fragt der Befehl das Passwort interaktiv ab
(`docker compose exec inor inor user create`).

Weitere Konten werden genauso angelegt, zum Beispiel ein Maintainer, der veröffentlichen darf, und
ein normaler Nutzer:

```bash
docker compose exec inor inor user create --username maint --role maintainer
docker compose exec inor inor user create --username reader
```

## 2. RION installieren

```bash
python3 -m pip install ./rion
rion config set server.url http://localhost:8000
rion login --username maint
```

`rion` lehnt ein unverschlüsseltes `http://` für andere Rechner als `localhost`, `127.0.0.1` und
`::1` ab, solange `rion config allow-insecure on` nicht gesetzt ist. Alle Einstellungen stehen in
einer einzigen kommentierten Datei, siehe [configuration.md](configuration.md).

## 3. Pakete veröffentlichen

Ein Paket ist ein `.tar.gz`-Archiv, siehe [package-format.md](package-format.md). Das Repository
enthält erfundene Beispielpakete:

```bash
cd examples && ./publish_demo.sh && cd ..
```

Wer ein neues Paket veröffentlicht, bekommt dafür automatisch das Recht `publish`.

## 4. Nutzern Zugriff geben

Rollen allein geben keinen Zugriff auf Pakete. Ein Administrator vergibt die Rechte je Paket:

```bash
docker compose exec inor inor permission grant reader demo-pdk read
docker compose exec inor inor permission list
```

`read` erlaubt Suchen, Info, Herunterladen und Installieren. `publish` erlaubt zusätzlich, Versionen
hochzuladen und zurückzuziehen (der Nutzer braucht außerdem die Rolle `maintainer` oder `admin`).

## 5. Installieren und prüfen

```bash
rion login --username reader
rion search demo
rion info demo-pdk
rion install demo-simmodels demo-flow-config
rion list
rion check
```

`demo-simmodels` braucht `demo-pdk` 1.x und `demo-flow-config` braucht `demo-pdk` 2.x. RION
installiert beide Generationen mit ihren jeweils eigenen `demo-stdcells`-Versionen nebeneinander
unter `~/.local/share/rion/packages/`. Warum das funktioniert, steht in
[dependency-resolution.md](dependency-resolution.md).

Wiederholbare Installationen mit einem Lockfile:

```bash
rion install --write-lock rion.lock demo-simmodels demo-flow-config
rion install --from-lock rion.lock          # auf einem anderen Rechner
```

## 6. Zugriff entziehen

```bash
docker compose exec inor inor user disable reader
```

Wird ein Nutzer gesperrt, werden alle seine Token auf einmal widerrufen. Bestehende Anmeldungen
funktionieren ab der nächsten Anfrage nicht mehr.

---

*Dieses Dokument wurde mit KI-Unterstützung geschrieben: Das KI-Modell Claude (Anthropic) hat es im Auftrag von Erik Skopp verfasst.*
