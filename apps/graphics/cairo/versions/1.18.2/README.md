# Cairo 1.18.2

Catalog-seeded compiler-farm app. Refine lifecycle/deps as needed.

- Source: `https://gitlab.freedesktop.org/cairo/cairo.git` @ `1.18.2`
- Build: `meson`
- macOS: Xlib and XCB are disabled. Cairo turns off Fontconfig on darwin, and those backends need its constants.
