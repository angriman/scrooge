# The app in Docker

A container that runs `scrooge serve` over the one database, a second one that fetches
prices every day and a third that backs the database up every day. Statements are imported and committed from the pages (or with
`docker compose exec`, below), and every device with a browser looks at them.

Any machine with Docker and Docker Compose runs it: a Linux server, a NAS (Synology,
QNAP, Unraid), a Raspberry Pi 4 or 5 with a 64-bit system, a Mac or a Windows PC with Docker
Desktop. The image is built for x86-64 and 64-bit ARM, and is public:
`ghcr.io/angriman/scrooge`.

## First time

In a folder of its own, say `~/scrooge`:

```sh
mkdir -p ~/scrooge/data && cd ~/scrooge
curl -fsSLO https://raw.githubusercontent.com/angriman/scrooge/main/deploy/compose.yaml
curl -fsSL -o .env https://raw.githubusercontent.com/angriman/scrooge/main/deploy/.env.example
```

1. **`.env`**: `SCROOGE_UID` and `SCROOGE_GID` are the user and group that own `data/`
   (`id -u` and `id -g` print them). The rest can stay as it is: the newest release, `data/`
   next to `compose.yaml`, port 8765. Make `data/` yourself, as that user: a folder Docker
   makes belongs to root, and the app could not write there.

2. **The setup**, once. It asks who you are, how your name is printed on statements, what
   is typed in a browser to reach the pages (`localhost`, the machine's name, its address,
   all of them) and a password for them:

   ```sh
   docker compose run --rm scrooge scrooge init --container
   ```

   It writes `data/users/<name>/`: the config, the rules, the categories, the instruments,
   `statements/` and the database, empty. Only `init` makes a database: the pages and every
   command refuse to start without one.

3. **Start**:

   ```sh
   docker compose up -d
   ```

4. Open `http://localhost:8765`, or the machine's name with `:8765` from another device: it
   asks for the password. Statements go in on the Import page.

## What is where

| In `data/` | What |
|---|---|
| `users/<name>/scrooge.yaml` | the config |
| `users/<name>/scrooge.db` | the database |
| `users/<name>/backups/` | the daily backups (`scrooge-backup-…Z.db`), and a copy of the database before every commit and before a new schema (the newest 10 of those are kept) |
| `users/<name>/originals/` | every statement imported, as it came |
| `users/<name>/rules.yaml`, `rules.<owner>.yaml` | the category rules, both people's and each one's |
| `users/<name>/categories.yaml` | the categories added to the built-in ones |
| `users/<name>/instruments.yaml` | the asset tab of what is held, bill maturities, price symbols |

The image holds only the code. Back up `data/`, and that is everything: the `backup` service
keeps copies of the database on this machine, not elsewhere (see Backups, every day).

A config in `data/scrooge.yaml` itself, with its paths under `/data`, is used instead of the
setup in `users/` (a setup made before `scrooge init` existed). If its database is not there
yet, `docker compose run --rm scrooge scrooge init --db /data/scrooge.db` makes an empty one
(the path the config names). The container reads the one setup there is; with several,
`SCROOGE_USER=<name>` in the `environment` of every service chooses.

The part of the config that `init --container` writes about the pages:

```yaml
serve:
  host: 0.0.0.0                       # every address of the container; compose.yaml says
                                      # which port of the machine leads there
  names: [localhost, nas.example.ts.net]  # every name or address typed in a browser
  password: scrypt$...                # the line `scrooge password` prints
```

The app refuses to start beyond its own container without the password, and answers only to
the names listed, besides `localhost` and `127.0.0.1`. A name added later goes in that list,
then `docker compose restart scrooge`.

## Commands

Day-to-day workflows — importing and categorizing statements, viewing coverage, entering
typed balances and positions, closing or quieting accounts, uncommitting statements,
refreshing prices, checking setup health, and taking verified backups — live in the web UI.

Host/container operations and scriptable commands run inside the container, in `/data`, from
the folder of `compose.yaml`:

```sh
# Bootstrap & host/container operations
docker compose run --rm scrooge scrooge init --container    # initial setup, hostnames, password
docker compose exec scrooge scrooge password                # generate a scrypt password digest
docker compose run --rm scrooge scrooge migrate --dry-run   # test a new schema on a copy
docker compose exec scrooge scrooge migrate-files           # preview legacy YAML rewrites (--write to apply)
docker compose exec scrooge scrooge keep originals-to-add/  # archive raw files for older imports

# Scripting, cron & terminal inspection (also available in Settings -> System / Transactions)
docker compose exec scrooge scrooge query --from 2026-09 --text rent
docker compose exec scrooge scrooge doctor                  # check schema, rules, originals, prices
docker compose exec scrooge scrooge backup                  # verified backup now, as the service does
docker compose exec scrooge scrooge prices                  # fetch missing daily closes and FX rates
```

A path given to a command is a path inside the container: under `/data`. For the complete CLI
and YAML reference (including terminal equivalents of browser actions), see
[docs/cli.md](../docs/cli.md).

## Prices, every day

The service `prices` runs `scrooge prices`, the one command that goes online (D10), as it
starts and then every 24 hours. It asks only for the days not stored yet, so a missed day is
caught up the next time. `docker compose logs prices` shows what it fetched.

To run it from the machine's own scheduler instead, remove that service from `compose.yaml`
and schedule `docker compose exec -T scrooge scrooge prices` in the folder of `compose.yaml`
(cron, a systemd timer, the NAS's task scheduler).

## Backups, every day

The service `backup` runs `scrooge backup` as it starts and then every 24 hours. It copies
the database with SQLite's backup API, which is consistent while the pages write, into
`users/<name>/backups/scrooge-backup-YYYYMMDDTHHMMSSZ.db` (the moment in UTC), checks the copy
as `doctor` does, and removes the older backups it made except:

- the newest of each of the last 7 days that have one,
- the newest of each of the last 8 weeks that have one,
- the newest of each of the last 12 months that have one.

That is at most 27 files, about a year back. Only files named like that are removed by it.
The copies made before a commit, a change of categories or a new schema
(`scrooge-YYYYMMDDTHHMMSS.db`) are another kind: after the operation succeeded, all but the
newest 10 are removed, and nothing else in the folder is ever touched. When the
copy is damaged it is kept, nothing is removed and the log says what is wrong:
`docker compose logs backup`.

They are on the same disk as the database, so a disk that fails takes both. Copy
`users/<name>/backups/` (or the whole `data/`) to another machine or a cloud drive too, with
what the machine offers: Hyper Backup or Cloud Sync on a Synology NAS, `rsync` from cron, a
backup program on the PC. A backup is one whole file: copying it while the service runs is
safe once its name ends in `Z.db` (it is written under a hidden `.part` name first).

To run it from the machine's own scheduler instead, remove the service from `compose.yaml`
and schedule `docker compose exec -T scrooge scrooge backup`.

### Restoring one

In the folder of `compose.yaml`, with `<name>` the setup's folder and the backup chosen:

```sh
docker compose stop                                   # nothing writes the database meanwhile
mv data/users/<name>/scrooge.db data/users/<name>/scrooge.db.before-restore
cp data/users/<name>/backups/scrooge-backup-20261005T030000Z.db data/users/<name>/scrooge.db
docker compose up -d
docker compose exec scrooge scrooge doctor            # the schema, the file, the rest
```

Keep the user and group of `.env` on the file (`chown`, or copy as that user): the container
writes it. A backup made before a new version is at an older schema, which the app brings up
to date as it starts, like an update (copying it into `backups/` first). What was committed
after the backup is not there: import those statements again; their originals are still in
`originals/`. A copy made before a commit (`scrooge-YYYYMMDDTHHMMSS.db`) is restored the same
way.

## A new version

```sh
docker compose pull
docker compose run --rm scrooge scrooge migrate --dry-run   # the new version, on a copy
docker compose up -d
docker image prune -f      # the image it replaced
```

With `:latest` in `SCROOGE_IMAGE` that is the newest release; with `:main`, the newest build of
main (see "For the maintainer"); with a tag, the update is that tag changed first. Going back is the same with the older tag.

`migrate --dry-run` runs the version just pulled, beside the one still serving the pages: it
reads the database without changing it, copies it into the container's `/tmp`, brings the
copy to the new schema one migration at a time and says how each went, checks the copy as
`doctor` does (`quick_check`, every reference between tables) and removes it. When it ends
with "the copy did not come through" (exit 1), do not go on with `up -d`: the pages keep
running the version they have, the database is as it was, and the output says which migration
failed and why. With nothing to migrate it says so, and checks the copy all the same.

A version with a new schema brings the database up to date as it starts, after copying it to
`backups/`; the log says so. When that fails the container does not start, and the log says
why and where the copy is. Everyone signs in again: sessions live in the app's memory.

Before an update, `scrooge doctor` (see Commands) says whether the database's schema is older
than the code's, which the new version would migrate, and whatever else is wrong: the rules,
the originals, the prices. It changes nothing. `migrate --dry-run`, above, is the new version
itself trying it.

After it, in the folder of `compose.yaml`:

1. `docker compose exec scrooge scrooge doctor`: the schema is the one the new version
   expects, and nothing else is wrong. When the container did not start, `exec` cannot reach
   it: `docker compose logs scrooge` says why.
2. When the version renamed categories, `docker compose exec scrooge scrooge migrate-files`
   says what it would change in the rules, `categories.yaml` and the config, and again with
   `--write` changes it, keeping each file as it was beside it. The old names are still read
   until then.
3. When prices were fetched by the machine's own scheduler before the `prices` service
   came, remove that task (on a Synology NAS: Control Panel > Task Scheduler). The service
   fetches them now (see Prices, every day).

## Looking at it

```sh
docker compose ps                 # running; the pages healthy once /login answers
docker compose logs -f            # what both printed; Ctrl-C to leave
docker compose restart scrooge    # after changing the config
docker compose down               # stop and remove the containers; the data stays
```

A container that keeps restarting says why in its log: no setup yet (step 2), a config
`serve` refuses, a data folder its user cannot write, a migration that failed.

## From other devices

- **At home**: the machine's name or address, listed in `names`.
- **Away**: a VPN such as Tailscale or WireGuard, the tailnet's name listed in `names`.
  `SCROOGE_PORT=100.x.y.z:8765` answers on the tailnet's address alone.
- **Behind a reverse proxy** (Caddy, Traefik, nginx) for HTTPS: `SCROOGE_PORT=127.0.0.1:8765`
  when the proxy runs on the same machine, the proxy's public name in `names`, and the proxy
  passing the `Host` it was asked for.

The pages hold a household's finances behind one password: keep them off the open internet.

## Platform notes

### Synology NAS

- The folder: `/volume1/docker/scrooge`, with `compose.yaml`, `.env` and `data/` in it
  (File Station, or a terminal on the NAS).
- `SCROOGE_UID`/`SCROOGE_GID`: `id <user>` in a terminal on the NAS, for the DSM user that
  owns `data/`; `sudo chown -R <uid>:<gid> /volume1/docker/scrooge/data` if needed.
- `chmod 755 /volume1/docker/scrooge/data`, as the user that owns it, before the first start.
  A folder made on a share takes the share's access lists, which let write the
  administrators group: the container runs as `SCROOGE_UID:SCROOGE_GID` alone, in no other
  group, and could only read. `chmod` gives the folder plain permissions instead, and the
  folders made in it follow.
- Container Manager > Project > Create: name `scrooge`, path `/volume1/docker/scrooge`, use
  the `compose.yaml` found there. Or in a terminal: `sudo docker compose up -d` there.
- Commands need `sudo`, and in a scheduled task or over ssh DSM's docker is
  `/usr/local/bin/docker`: no login shell puts it on the `PATH`.

### Raspberry Pi

A 64-bit Raspberry Pi OS (or any arm64 system) on a Pi 4 or 5; a 32-bit system cannot run the
image. Docker's convenience script installs Docker with Compose.

### Mac and Windows

Docker Desktop. `SCROOGE_UID`/`SCROOGE_GID` as `id -u` and `id -g` print on a Mac; on
Windows the defaults work.

## Building the image yourself

From a clone of the repository, for the machine's own processor:

```sh
docker build -t scrooge:local .
```

and `SCROOGE_IMAGE=scrooge:local` in `.env`. For another machine:
`docker build --platform linux/arm64 -t scrooge:local .` (or `linux/amd64`), then
`docker save scrooge:local | gzip > scrooge.tar.gz` and `docker load -i scrooge.tar.gz` there.

## For the maintainer: releases

Every tag `v*` pushed to GitHub runs CI and the container smoke test and, when they pass,
builds the image for both processors and pushes `ghcr.io/<owner>/scrooge:<tag>` and
`:latest` (`.github/workflows/release.yml`). Nothing is built where the app runs.

```sh
make release VERSION=v1.2.3     # tag main, push the tag, wait for GitHub to build the image
make deploy-update              # where the app runs: pull it, try its migrations on a copy,
                                # restart, drop the image replaced
```

A deployment needs no tag: `make deploy` runs the same workflow by hand on main, which pushes
`:sha-<commit>` and moves `:main` (`:latest` stays on the newest release), waits for it, then
runs `deploy-update`. The app follows it with `SCROOGE_IMAGE=ghcr.io/<owner>/scrooge:main` in
its `.env`; the page footer says which commit it runs.

Then the steps after an update of "A new version", where the app runs: `doctor` first.

`deploy-update` runs the four commands of "A new version" over ssh, and stops before `up -d`
when `migrate --dry-run` fails: the app keeps the version it runs. Where is set in
`Makefile.local` (git-ignored), for example for a Synology NAS:

```make
DEPLOY_HOST = nas                     # a Host of ~/.ssh/config
DEPLOY_DIR = /volume1/docker/scrooge  # the folder of compose.yaml
DEPLOY_DOCKER = /usr/local/bin/docker # by its path: ssh gives no login shell
DEPLOY_SUDO = sudo                    # asks the DSM password
```

A release whose `make check` fails builds no image, and the app keeps running the one it has.
