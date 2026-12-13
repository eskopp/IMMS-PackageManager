---
title: RION and INOR
layout: hextra-home
---

{{< hextra/hero-badge link="docs/security/" >}}
  <span>Created with AI assistance</span>
  {{< icon name="arrow-circle-right" attributes="height=14" >}}
{{< /hextra/hero-badge >}}

<div class="hx:mt-6 hx:mb-6">
{{< hextra/hero-headline >}}
  Distribute and install packages for design data&nbsp;<br class="hx:sm:block hx:hidden" />securely
{{< /hextra/hero-headline >}}
</div>

<div class="hx:mb-12">
{{< hextra/hero-subtitle >}}
  RION is the command-line package manager, INOR the server that goes with it.&nbsp;<br class="hx:sm:block hx:hidden" />Versioned packages with dependencies, permissions and verified installation.
{{< /hextra/hero-subtitle >}}
</div>

<div class="hx:mb-6">
{{< hextra/hero-button text="Read the documentation" link="docs/" >}}
{{< hextra/hero-button text="View the presentation (German)" link="/presentation/" style="background:transparent;color:inherit;border:1px solid currentColor;" >}}
{{< hextra/hero-button text="Presentation as PDF (German)" link="/pdf/imms-rion-inor.pdf" style="background:transparent;color:inherit;border:1px solid currentColor;" >}}
</div>

<div class="hx:mt-6"></div>

{{< hextra/feature-grid >}}
  {{< hextra/feature-card
    title="Dependencies with a lock file"
    subtitle="RION resolves dependencies, reports conflicts before downloading and writes the result to a lock file that can be repeated exactly."
    link="docs/dependency-resolution/"
  >}}
  {{< hextra/feature-card
    title="Parallel versions"
    subtitle="Two process generations of the same library exist side by side. A new version never overwrites the old one."
    link="docs/package-format/"
  >}}
  {{< hextra/feature-card
    title="Verified installation"
    subtitle="The checksum is compared and the archive is checked before it is unpacked. The installation is all or nothing: if it is interrupted, nothing is left behind."
    link="docs/security/"
  >}}
  {{< hextra/feature-card
    title="Roles and permissions"
    subtitle="Roles, permissions per package, accounts that can be blocked at once and a log of all important actions on the server."
    link="docs/api/"
  >}}
  {{< hextra/feature-card
    title="Operation with Docker"
    subtitle="INOR runs as a container behind an HTTPS proxy, the ready-made image is on ghcr.io. Backup and restore are described and were tried in the practical test."
    link="docs/docker/"
  >}}
  {{< hextra/feature-card
    title="Tested"
    subtitle="More than 150 automated tests and a practical test on a real server. The results are open in the test report (in German)."
    link="documents/"
  >}}
{{< /hextra/feature-grid >}}

<div class="content hx:mx-auto hx:max-w-(--hx-page-width) hx:px-6 hx:mt-12">

## Try it in five minutes

Start the server (needs Docker), create an account, install the client and log in:

```bash
docker compose up -d
printf '%s\n' 'choose-a-long-password' | docker compose exec -T inor inor user create --username admin --password-stdin

python3 -m pip install ./rion
rion config set server.url http://localhost:8000
rion login --username admin
```

With the invented example packages:

```bash
cd examples && ./publish_demo.sh && cd ..
rion install demo-simmodels demo-flow-config
rion list
rion check
```

The full guide is in the [quickstart](docs/quickstart/).

## What there is

{{< cards >}}
  {{< card link="docs/" title="Documentation" subtitle="Quickstart, structure, package format, commands, interface, security and operation." icon="book-open" >}}
  {{< card link="/presentation/" title="Presentation" subtitle="The slides in the browser, with arrow keys and full screen. In German." icon="presentation-chart-bar" >}}
  {{< card link="documents/" title="Documents" subtitle="Requirements specification, functional specification, test report and the comparison with 2022 as PDF. In German." icon="document-text" >}}
{{< /cards >}}

## Good to know

{{< callout type="warning" >}}
**Created with AI assistance.** The code, the tests, the documentation and this page were written by the AI Claude (Anthropic) on the instruction of Erik Skopp. Erik Skopp set the goals and decisions and accompanied the work. The code has not been fully checked by a person and has not been examined independently.
{{< /callout >}}

{{< callout type="info" >}}
**Independent.** This is a re-implementation of an idea from a student project of 2022. It is not made on behalf of IMMS and is not supported or endorsed by any body. All example packages are invented.
{{< /callout >}}

**State:** user and token management, roles and permissions per package, publishing and downloading, resolution with a lock file, parallel versions and verified installation work and are tested. Not implemented are package signatures, several servers, an offline cache, project-local environments, a time limit on login attempts and backtracking in the resolution. RION is developed and tested on Linux only. The source is on [GitHub](https://github.com/eskopp/IMMS-PackageManager), the license is MIT.

</div>
