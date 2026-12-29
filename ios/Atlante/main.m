// Punto d'ingresso minimo: tutto il resto (UIApplication, finestra, Metal) lo crea
// winit dentro la libreria Rust. Il bridging header dichiara atlante_ios_main.
#import <Foundation/Foundation.h>
#include "Atlante-Bridging-Header.h"

int main(int argc, char *argv[]) {
    @autoreleasepool {
        return atlante_ios_main();
    }
}
