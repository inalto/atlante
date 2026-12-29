// Dichiarazione dell'entry point C esportato da crates/atlante-app (lib.rs).
#ifndef ATLANTE_BRIDGING_HEADER_H
#define ATLANTE_BRIDGING_HEADER_H

/// Avvia l'applicazione. Con winit/UIKit non ritorna mentre l'app e' in esecuzione;
/// restituisce 1 se l'avvio fallisce.
int atlante_ios_main(void);

#endif
