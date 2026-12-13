---
title: RION und INOR
layout: hextra-home
---

{{< hextra/hero-badge link="/en/docs/security/" >}}
  <span>Mit KI-Unterstützung erstellt</span>
  {{< icon name="arrow-circle-right" attributes="height=14" >}}
{{< /hextra/hero-badge >}}

<div class="hx:mt-6 hx:mb-6">
{{< hextra/hero-headline >}}
  Pakete für Entwurfsdaten&nbsp;<br class="hx:sm:block hx:hidden" />sicher verteilen und installieren
{{< /hextra/hero-headline >}}
</div>

<div class="hx:mb-12">
{{< hextra/hero-subtitle >}}
  RION ist der Paketmanager für die Kommandozeile, INOR der Server dazu.&nbsp;<br class="hx:sm:block hx:hidden" />Versionierte Pakete mit Abhängigkeiten, Rechten und geprüfter Installation.
{{< /hextra/hero-subtitle >}}
</div>

<div class="hx:mb-6">
{{< hextra/hero-button text="Dokumentation lesen" link="docs/" >}}
{{< hextra/hero-button text="Präsentation ansehen" link="/presentation/" style="background:transparent;color:inherit;border:1px solid currentColor;" >}}
{{< hextra/hero-button text="Präsentation als PDF" link="/pdf/imms-rion-inor.pdf" style="background:transparent;color:inherit;border:1px solid currentColor;" >}}
</div>

<div class="hx:mt-6"></div>

{{< hextra/feature-grid >}}
  {{< hextra/feature-card
    title="Abhängigkeiten mit Lockfile"
    subtitle="RION löst Abhängigkeiten auf, meldet Konflikte vor dem Herunterladen und schreibt einen Stand in eine Sperrdatei, die sich genau wiederholen lässt."
    link="/en/docs/dependency-resolution/"
  >}}
  {{< hextra/feature-card
    title="Parallele Versionen"
    subtitle="Zwei Prozessgenerationen derselben Bibliothek liegen nebeneinander. Eine neue Version überschreibt die alte nie."
    link="/en/docs/package-format/"
  >}}
  {{< hextra/feature-card
    title="Geprüfte Installation"
    subtitle="Die Prüfsumme wird verglichen und das Archiv vor dem Auspacken geprüft. Die Installation ist ganz oder gar nicht, bei einem Abbruch bleibt nichts zurück."
    link="/en/docs/security/"
  >}}
  {{< hextra/feature-card
    title="Rollen und Rechte"
    subtitle="Rollen, Rechte je Paket, sofort sperrbare Konten und ein Protokoll aller wichtigen Aktionen auf dem Server."
    link="/en/docs/api/"
  >}}
  {{< hextra/feature-card
    title="Betrieb mit Docker"
    subtitle="INOR läuft als Container hinter einem HTTPS-Proxy, das fertige Image gibt es auf ghcr.io. Sicherung und Wiederherstellung sind beschrieben und im Praxistest ausprobiert."
    link="/en/docs/docker/"
  >}}
  {{< hextra/feature-card
    title="Getestet"
    subtitle="Mehr als 150 automatische Tests und ein Praxistest auf einem echten Server. Die Ergebnisse stehen offen im Testprotokoll."
    link="dokumente/"
  >}}
{{< /hextra/feature-grid >}}

<div class="content hx:mx-auto hx:max-w-(--hx-page-width) hx:px-6 hx:mt-12">

## In fünf Minuten ausprobieren

Server starten (braucht Docker), Konto anlegen, Client installieren und anmelden:

```bash
docker compose up -d
printf '%s\n' 'choose-a-long-password' | docker compose exec -T inor inor user create --username admin --password-stdin

python3 -m pip install ./rion
rion config set server.url http://localhost:8000
rion login --username admin
```

Mit den erfundenen Beispielpaketen:

```bash
cd examples && ./publish_demo.sh && cd ..
rion install demo-simmodels demo-flow-config
rion list
rion check
```

Die ganze Anleitung steht im [Schnellstart](/en/docs/quickstart/) (auf Englisch).

## Was es gibt

{{< cards >}}
  {{< card link="docs/" title="Dokumentation" subtitle="Schnellstart, Aufbau, Paketformat, Befehle, Schnittstelle, Sicherheit und Betrieb. Auf Englisch." icon="book-open" >}}
  {{< card link="/presentation/" title="Präsentation" subtitle="Die Folien im Browser, mit Pfeiltasten und Vollbild." icon="presentation-chart-bar" >}}
  {{< card link="dokumente/" title="Dokumente" subtitle="Lastenheft, Pflichtenheft, Testprotokoll und der Vergleich mit 2022 als PDF." icon="document-text" >}}
{{< /cards >}}

## Gut zu wissen

{{< callout type="warning" >}}
**Mit KI-Unterstützung erstellt.** Der Code, die Tests, die Dokumentation und diese Seite wurden von der KI Claude (Anthropic) auf Anweisung von Erik Skopp geschrieben. Erik Skopp hat Ziele und Entscheidungen vorgegeben und die Arbeit begleitet. Der Code wurde nicht vollständig von einer Person geprüft und nicht unabhängig untersucht.
{{< /callout >}}

{{< callout type="info" >}}
**Unabhängig.** Dies ist eine Neuimplementierung einer Idee aus einem Studierendenprojekt von 2022. Sie entsteht nicht im Auftrag von IMMS und wird von keiner Stelle unterstützt oder gebilligt. Alle Beispielpakete sind erfunden.
{{< /callout >}}

**Stand:** Nutzer- und Token-Verwaltung, Rollen und Rechte je Paket, Veröffentlichen und Herunterladen, Auflösung mit Lockfile, parallele Versionen und die geprüfte Installation funktionieren und sind getestet. Nicht umgesetzt sind Paketsignaturen, mehrere Server, ein Offline-Cache, projektlokale Umgebungen, eine zeitliche Begrenzung der Anmeldeversuche und Backtracking bei der Auflösung. RION wird nur unter Linux entwickelt und getestet. Der Quelltext steht auf [GitHub](https://github.com/eskopp/IMMS-PackageManager), die Lizenz ist MIT.

</div>
