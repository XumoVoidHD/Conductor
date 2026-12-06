# Plan 01: Settings Hub & Unified Deploy-and-Run Flow

## Goal

Reorganize Conductor around a clean separation between **account/asset setup** and **strategy deployment**:

- Move personal account controls, broker credentials, and reusable strategy configurations into a dedicated **Settings** page accessed by clicking your **username in the top-left header**.
- Streamline the **Main Deploy Page** so a user simply picks a mode (**Live**, **Paper**, or **Backtesting**), selects a saved **Strategy Config** and **Broker**, clicks **Deploy**, and the strategy **starts running immediately**.

---

## Why This Matters

- **Decluttered deploy experience:** Today, broker credential forms and account details sit alongside trading execution, while strategy configuration presets do not have a dedicated home. Moving setup into **Settings** keeps the main workspace focused on deploying and monitoring active strategies.
- **Reusable strategy setups:** Users should be able to save multiple named configurations for their strategies (different instruments, timeframes, risk sizes, or indicator settings) once and reuse them across Live, Paper, and Backtesting runs.
- **One-step launch:** Deploying a strategy should mean it starts running right away, rather than requiring extra manual steps after deployment.

---

## What We Want to Achieve

### 1. Top-Left Username Trigger & Settings Page

- **Entry point:** Clicking the signed-in username in the top-left area of the header navigates to the **Settings** page (accessible consistently across both desktop and mobile screens).
- **Navigation structure:** Settings provides clear tabs or sections for:
  1. **My Profile**
  2. **Broker Vault**
  3. **Strategy Configs**
- **Easy return:** Users can move cleanly between Settings and the main Deploy / Dashboard workspace without losing orientation.

---

### 2. Settings → My Profile

Give every user a personal space to review and manage their account basics:

- **Account overview:** Display core account information — username, email address, account role, account status, and trading node quota usage.
- **Basic profile management:** Allow users to view and update general account details (such as contact email or basic preferences).
- **Password reset & change:**
  - Allow signed-in users to change their password by confirming their current password and setting a new one, with clear validation and confirmation feedback.
  - Provide a straightforward password reset capability for recovering or resetting account access.
  - Protect the account when a password is changed or reset (such as invalidating older sessions cleanly).
- **Session controls:** Provide clear sign-out and general account actions in one predictable place.

---

### 3. Settings → Broker Vault

Centralize broker credential management inside Settings so users configure brokers once and pick them cleanly when deploying:

- **Supported broker selection:** Present a selector of supported brokers (such as Bybit and Interactive Brokers, structured so additional supported brokers can be added cleanly over time).
- **Dynamic credential fields:** Selecting a broker displays only the fields and connection details required for that broker, along with a friendly profile label and target environment (e.g., Live / Mainnet vs. Paper / Testnet).
- **Save & store securely:** Save validated broker profiles to the user's private vault so they are immediately available on the main deploy page.
- **Manage saved profiles:**
  - List all saved broker profiles with sensitive credentials masked so raw keys, secrets, or passwords are never exposed back in the UI after saving.
  - Support updating/replacing credentials or deleting profiles that are no longer needed.
  - Clearly show each profile's broker type and environment (live vs. paper/testnet) so users never confuse a live account with a sandbox account.

---

### 4. Settings → Strategy Configs

Create a dedicated home for storing, organizing, and creating reusable strategy configurations:

- **Stored configs library:** Display all saved strategy configurations owned by the user, showing each config's name, associated strategy, and a clear summary of its key settings (such as instrument/symbol, timeframe, position sizing, and strategy parameters).
- **Create a new config:**
  - Choose which available strategy the configuration is for.
  - Give the configuration a descriptive name (and optional notes) so multiple variations of the same strategy can coexist (for example, different symbols or parameter presets).
  - Start pre-populated from the strategy's default settings (or clone an existing config) so users can customize parameters quickly without starting from scratch.
  - Validate required fields and parameter ranges before saving.
- **Edit, duplicate, and delete configs:**
  - Allow users to update a saved config, duplicate an existing one to test a variation, or delete configs they no longer need.
  - Modifying or deleting a stored config must not alter already-running deployments; active runs keep the configuration they were launched with.

---

### 5. Main Deploy Page & Immediate Execution

Make the main page a focused **Deploy & Monitor** workspace built around a simple, safe workflow:

- **Three clear choices to deploy:**
  1. **Execution Mode:** Choose **Live**, **Paper**, or **Backtesting**.
  2. **Strategy Config:** Select one of your saved strategy configurations from Settings → Strategy Configs (showing its underlying strategy and key parameters, with a quick link to create a config if none exist yet).
  3. **Broker:** Select a broker profile from your Settings → Broker Vault (with a quick link to add one if none match the chosen mode).
- **Mode & broker safety guardrails:**
  - Live mode requires a compatible live/mainnet broker profile and prevents accidentally selecting a sandbox-only profile for live trading (or warns/blocks mismatches clearly).
  - Paper mode pairs with compatible paper/testnet broker profiles and blocks live/mainnet credentials from being used in paper runs.
  - Backtesting mode runs simulations without requiring or exposing live execution credentials (using historical simulation settings and optional venue/instrument context as needed).
- **Deploy starts running immediately:**
  - Clicking **Deploy** launches the strategy and **starts it running automatically** — no extra manual "Start / Run" step required afterward.
  - In **Live** and **Paper** modes, the trading worker boots, connects with the selected broker credentials and strategy config, and enters a running state right away.
  - In **Backtesting** mode, deploying starts the backtest job right away so the user can watch its progress and review results once complete.
- **Active runs & monitoring:**
  - The main workspace continues to show active trading workers, backtest runs, live status, logs, trades/positions/orders, and lifecycle controls (such as halt, stop, restart, or delete).

---

## End-to-End User Journey

1. User signs in and clicks their **username in the top-left header** to open **Settings**.
2. In **My Profile**, they can check account details or reset/update their password.
3. In **Broker Vault**, they pick a supported broker, enter the required credentials, label it (e.g., Live or Paper), and save it.
4. In **Strategy Configs**, they view stored configs or create a new named config for a strategy with their desired parameters.
5. Returning to the **Main Deploy Page**, they pick **Live**, **Paper**, or **Backtesting**, select their saved **Strategy Config**, select the **Broker** they want to run it with, and click **Deploy** — and the strategy immediately starts running.

---

## Success Criteria

- Clicking the username in the top-left opens the Settings experience cleanly on all screen sizes.
- Users can manage basic profile settings and reset/change their password from **My Profile**.
- Users can select a supported broker, enter only the required credentials for that broker, save it in **Broker Vault**, and see secrets masked afterward.
- Users can browse all saved strategy configs, create new configs, and edit/duplicate/delete them in **Strategy Configs**.
- On the **Main Deploy Page**, users can choose **Live / Paper / Backtesting**, pick a saved **Strategy Config** and **Broker**, and clicking **Deploy** starts the strategy running immediately with clear mode-safety checks.


## Implementation status — 2026-12-06

The avatar menu now opens User settings, Strategies, and Broker Vault. Saved private strategy presets and broker profile replacement are persisted through the API; dashboard deployment includes configuration edits and a saved broker profile with mode and venue guards. See the settings/UI validation entry in `testing.md` for evidence and scope.

Account settings reuse existing account information, quota, refresh, and logout APIs. Self-service email/password changes and password recovery remain future backend work. Historical backtest execution remains dependent on the existing worker; this implementation preserves job queueing and passes the chosen strategy configuration. No new trading lifecycle or automatic-run behavior was introduced beyond the existing deployment path.
