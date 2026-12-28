# Stedra mobile launcher

This Capacitor app is a small iOS and Android launcher for the hosted Stedra web interface. It
does not bundle or reimplement the Stedra screens: it stores the hosted UI URL and opens it in
Safari View Controller on iOS or a Chrome Custom Tab on Android. The hosted web app continues to
connect to the Stedra API and handle Dex sign-in.

Enter the browser-interface URL, not the Stedra server/API URL. Use HTTPS for production. HTTP is
accepted only for loopback addresses while running the Vite development server. The repository
contains source projects, not signed or store-published mobile packages.

## Develop

From this directory:

```sh
npm install
npm run dev
npm test
npm run typecheck
npm run build
npm run cap:sync
```

The initial screen saves a hosted web-app URL locally. Select **Open Stedra** to launch it in the
platform's in-app system browser. Close that browser view to return to the launcher and change or
forget the saved URL.

## Build for a device

Install the native platform toolchain first: Xcode for iOS, or Android Studio and the Android SDK
for Android. Then run `npm run cap:sync` and open the relevant project:

```sh
npm run cap:open:ios
npm run cap:open:android
```

Build, sign, and distribute from Xcode or Android Studio using the appropriate platform
credentials. Before release, verify the hosted UI's Dex sign-in and API CORS settings against the
target deployment.
