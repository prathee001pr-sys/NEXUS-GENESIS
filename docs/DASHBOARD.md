# GENESIS local dashboard

From the cumulative feature-branch checkout, install the tested Python dependencies (Pillow, NumPy, OpenCV; FFmpeg and eSpeak for the existing production features). Run:

    python -m studio.dashboard --root workspace --port 8765

Open http://127.0.0.1:8765 in the browser on the same device. Enter the private access code printed by the terminal; it changes on server restart. Sign out invalidates the session. Do not put the access code in public files or GitHub.

Views: Projects (status, findings and five-role tasks), Engines (inventory, not proof of real model readiness), EVOLVE (active color preference and recent feedback count), Import (validated structured screenplay JSON). The example screenplay is studio/example_screenplay.json. Registering a mixed-media plan does not render or release anything. Use the existing CLI for reviewed media generation, rendering, approval and EVOLVE changes.

The web manifest and service worker provide a standalone app shell on compatible browsers. On Android, the server must be reachable at the phone's own 127.0.0.1:8765, e.g. when running a compatible local Python environment or via a trusted USB development tunnel with adb reverse on an attached development machine. Then Chrome may offer Add to Home screen / Install app. These device steps have not been tested. A remote GPU host is not automatically reachable; secure authenticated HTTPS remote deployment is a separate task. Do not bind this HTTP server to a public or LAN address, expose it through a public tunnel, or disable origin checks.

The shell contains no project data; API responses use no-store and are not handled by the service-worker cache. Offline production is unavailable. Security controls assume a trusted local machine; this is not a production authentication service. Real HTTP integration tests verify owner access, origin/host checks, import, handoff and static PWA resources; physical Android and browser automation remain pending.
