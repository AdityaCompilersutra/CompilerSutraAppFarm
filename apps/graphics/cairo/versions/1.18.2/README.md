# Cairo 1.18.2

Catalog-seeded compiler-farm app. Refine lifecycle/deps as needed.

- Source: `https://gitlab.freedesktop.org/cairo/cairo.git` @ `1.18.2`
- Build: `meson`
- macOS: Xlib and XCB are disabled. Cairo turns off Fontconfig on darwin, and those backends need its constants.
- macOS: only `libcairo` is compiled, and the optional tests, GLib, libspectre, and bfd features are off. This skips cairo's utilities, including the cairo-script code whose LZO include path fails with Homebrew's lzo.
