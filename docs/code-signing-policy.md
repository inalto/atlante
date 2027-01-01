# Code signing policy

Atlante is preparing its application to SignPath Foundation. No Windows release is signed yet; releases up to and including 0.4.1 are unsigned. Once the project is accepted, Windows releases will be signed under this policy.

Free code signing provided by [SignPath.io](https://about.signpath.io), certificate by [SignPath Foundation](https://signpath.org)

## Team roles

- Authors (committers): [inalto](https://github.com/inalto)
- Reviewers: [inalto](https://github.com/inalto)
- Approvers: [inalto](https://github.com/inalto)

Changes proposed by anyone else are reviewed by a team member before they are merged. Every signing request is approved by hand. All team members use multi-factor authentication on GitHub and SignPath.

## What is signed

Only `atlante.exe` and the Windows installer, built from this repository by the [Windows workflow](https://github.com/inalto/atlante/actions/workflows/windows.yml) on GitHub-hosted runners. The macOS app is signed separately by Martini Multimedia s.a.s. with an Apple Developer ID.

## Privacy policy

Atlante works offline. It collects no personal data, has no telemetry and no accounts. Favourites and settings stay in a local file.

When it starts, the program asks the GitHub API for the number of the latest Atlante release. The request carries no information about the user or the computer; like any web server, GitHub sees the IP address it comes from ([GitHub privacy statement](https://docs.github.com/site-policy/privacy-policies/github-general-privacy-statement)). The check can be turned off in **Altro > Impostazioni > Aggiornamenti**. Nothing is downloaded or installed automatically.

Links to sources open in the browser only when the user clicks them.

## Uninstalling

The installer adds Atlante to the list of installed apps, where it can be removed. Preferences are kept in `%APPDATA%\Atlante`; delete that folder to remove them too.
