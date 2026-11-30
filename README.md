# Quest-Beings

A live **AWS cloud quiz arena**. Players join a timed challenge, answer AWS questions against the clock, and climb a **real-time leaderboard** powered by Redis.

**Live demo:** https://quest-beings.nazath-aws-journey.online

![Quest-Beings home page with a live challenge](docs/home.png)

## Features

- Timed multiple-choice AWS questions (15 seconds each)
- Scoring: 100 points per correct answer plus up to 50 speed-bonus points
- **Live leaderboard** that updates every 3 seconds without a page reload
- Daily **streak** tracking
- Sign up with email and password, or **Sign in with Google** (OAuth 2.0 / OpenID Connect) with profile avatars
- **Admin page** to create and end challenges (restricted to allow-listed, Google-verified accounts)
- Responsive dark UI built with Bootstrap 5

## Screenshots

| | |
|---|---|
| **Quiz** (15 seconds per question)<br>![Quiz page](docs/quiz.png) | **Results and live leaderboard**<br>![Results page](docs/results.png) |
| **Sign in** (email or Google)<br>![Login page](docs/login.png) | **Admin: challenges list**<br>![Admin challenges list](docs/admin.png) |
| **Admin: create a challenge**<br>![Admin new challenge form](docs/admin-new.png) | |

**On a phone** (responsive layout):

<p>
  <img src="docs/mobile-home.png" alt="Home page on mobile" width="240">
  &nbsp;&nbsp;
  <img src="docs/mobile-login.png" alt="Login page on mobile" width="240">
</p>

## Architecture

```
 Browser
    |  HTTPS (Let's Encrypt certificate)
    v
 Nginx  (reverse proxy, TLS termination, port 80/443)
    |  HTTP on 127.0.0.1:8000
    v
 Gunicorn  (2 workers, managed by systemd)
    |
    v
 Flask app ----> Redis (Docker)   leaderboard, quiz progress, streaks
    |
    +---------> SQLite            users, challenges, questions, attempts
```

All of it runs on a single **AWS EC2** (Ubuntu 24.04) instance with an Elastic IP. DNS for the custom domain is an `A` record that points to the Elastic IP.

### CI/CD pipeline

```
 Pull request to main          Merge / push to main
        |                              |
        v                              v
   test job                       test job
 (pytest + Redis)               (pytest + Redis)
                                       |  only if tests pass
                                       v
                                  deploy job
                      1. assume an AWS IAM role through GitHub OIDC (no stored keys)
                      2. open SSH in the security group for this runner's IP only
                      3. SSH to EC2: git pull, pip install, restart the service
                      4. health check on the live HTTPS site
                      5. close the SSH rule again (runs even if the deploy fails)
```

Defined in `.github/workflows/deploy.yml`. Pull requests only run the tests. Deployment runs only after a merge to `main`.

A successful run: the `test` job passes, then the `deploy` job runs.

![GitHub Actions run with the test and deploy jobs both green](docs/pipeline.png)

The deploy job has no stored AWS keys. It assumes an IAM role that can only add and remove one security-group rule, and only this repository's `main` branch is allowed to assume it (account and resource IDs are hidden):

| Permissions: what the role can do | Trust policy: who can assume it |
|---|---|
| ![IAM permission policy](docs/iam-policy.png) | ![IAM role trust policy](docs/iam-trust.png) |

### How Redis is used

| Purpose | Redis structure | Key |
|---|---|---|
| Leaderboard | Sorted set (`ZADD`, `ZREVRANGE`) | `lb:<challenge>` |
| In-progress quiz state | Hash with a 1-hour TTL | `quiz:<user>:<challenge>` |
| Streak counter | String with atomic `INCR` | `streak:<user>`, `lastplayed:<user>` |

SQLite is the permanent record. If Redis loses data, the leaderboard is rebuilt from SQLite (`ensure_leaderboard`). Redis operations that must happen together run in a **pipeline**.

The leaderboard on the page refreshes by calling `/leaderboard` every 3 seconds (browser DevTools, Network tab). Each call takes about 60 to 100 ms:

![Browser network panel showing repeated leaderboard requests with status 200](docs/network-polling.png)

## Tech stack

- **Backend:** Python, Flask 3, Flask-SQLAlchemy, Flask-Login
- **Auth:** Authlib (Google OAuth), password hashing with Werkzeug
- **Data:** Redis 8 (Docker), SQLite
- **Frontend:** Jinja templates, Bootstrap 5, vanilla JavaScript
- **Infra:** AWS EC2, Nginx, Gunicorn, systemd, Docker, Let's Encrypt (certbot)
- **CI/CD:** GitHub Actions, pytest, AWS IAM role with GitHub OIDC
- **Source control:** Git and GitHub, feature branches merged through pull requests

## Run it locally

Requirements: Python 3.11+, Docker.

```bash
# 1. Clone
git clone https://github.com/nazzzuto/Quest-Beings.git
cd Quest-Beings

# 2. Virtual environment and dependencies
python -m venv .venv
# Windows: .venv\Scripts\activate     macOS/Linux: source .venv/bin/activate
python -m pip install -r requirements.txt

# 3. Start Redis
docker run -d --name redis -p 6379:6379 --restart unless-stopped redis

# 4. Configure environment
cp .env.example .env      # then edit the values (see below)

# 5. Seed the first challenge and run
python seed.py
python app.py
```

Open http://localhost:5000.

### Run the tests

```bash
python -m pip install -r requirements-dev.txt
python -m pytest -v
```

### Environment variables

| Variable | Description |
|---|---|
| `SECRET_KEY` | Signs session cookies. Use a long random value (`python -c "import secrets; print(secrets.token_hex(32))"`). |
| `GOOGLE_CLIENT_ID` / `GOOGLE_CLIENT_SECRET` | OAuth client from Google Cloud Console. |
| `ADMIN_EMAILS` | Comma-separated emails allowed to use `/admin` (must sign in with Google). |
| `REDIS_URL` | Optional. Defaults to `redis://localhost:6379/0`. |

For Google login, add `http://localhost:5000/auth/google/callback` as an authorized redirect URI in your OAuth client. Never commit `.env`.

## Project structure

```
Quest-Beings/
├── app.py               # Flask app: models, Redis helpers, routes
├── seed.py              # Creates the starter AWS challenge and questions
├── requirements.txt
├── requirements-dev.txt # Test tools (pytest)
├── pytest.ini
├── .env.example
├── tests/               # Automated tests
├── .github/workflows/   # GitHub Actions pipeline (test and deploy)
└── templates/           # base, home, login, signup, quiz, results, admin, privacy
```

## Deployment notes

1. Launch an Ubuntu EC2 instance. Security group: SSH from my IP only, HTTP and HTTPS open to the world.
2. Install Docker, run Redis with `--restart unless-stopped`, clone the repo and create a virtualenv.
3. Run Gunicorn on `127.0.0.1:8000` under a **systemd** service so it starts on boot and restarts on failure.
4. Put **Nginx** in front as a reverse proxy.
5. Point an `A` record at the Elastic IP, then run `certbot --nginx` for HTTPS and automatic renewal.
6. Flask sits behind a proxy, so `ProxyFix` makes it trust Nginx's `X-Forwarded-*` headers. Without it, OAuth redirect URLs would be built as `http://`.
7. Automatic deploys: a dedicated SSH deploy key is added to the server, and GitHub Actions assumes an IAM role (trusted only by this repo's `main` branch through OIDC) that can do one thing: add and remove an inbound rule on the instance's security group. Secrets (`EC2_HOST`, `EC2_USER`, `EC2_SSH_KEY`, `AWS_ROLE_ARN`, `AWS_REGION`, `EC2_SG_ID`) are stored in GitHub Actions secrets.

### Deployment screenshots

| EC2 instance running (IDs hidden) | Security group inbound rules (SSH source hidden) |
|---|---|
| ![EC2 instance quest-beings-server running](docs/aws-ec2.png) | ![Security group: HTTP and HTTPS open, SSH restricted](docs/security-group.png) |

HTTPS with a valid Let's Encrypt certificate:

![Browser showing a secure connection and valid certificate](docs/https-secure.png)

## Security choices

- Session cookies are signed with `SECRET_KEY` and use `SameSite=Lax`
- Passwords are hashed, never stored in plain text
- Leaderboard JavaScript writes names with `textContent` (no HTML injection)
- Google accounts are never auto-merged into an existing password account
- Admin routes require an allow-listed, Google-verified email
- Secrets live in a `chmod 600` `.env` on the server and are excluded from Git
- SSH is open only to my own IP; during a deploy the pipeline opens port 22 for the runner's single IP and closes it afterwards
- The deploy uses a least-privilege IAM role through GitHub OIDC, so there are no long-lived AWS access keys in GitHub

## What I learned

- Choosing the right Redis data structure for each job (sorted set, hash with TTL, atomic counters)
- Why a reverse proxy and an application server are separate (Nginx and Gunicorn)
- How OAuth 2.0 redirects, DNS records and TLS certificates fit together
- Running a service reliably with systemd, and diagnosing real deploy errors (port conflicts, Docker permissions, blocked packages)
- Building a CI/CD pipeline with GitHub Actions, and using OIDC with an IAM role instead of stored credentials (debugging the trust policy with CloudTrail)

## Roadmap

- [x] GitHub Actions: deploy to EC2 automatically on merge to `main`
- [x] Automated tests in CI (basic route and access checks)
- [ ] More tests: quiz scoring and Redis leaderboard logic
- [ ] Rate limiting on login and answer endpoints
- [ ] More question sets and categories

## Author

Built by **Nazath** as a cloud portfolio project.
