package app.atlante

import android.os.Bundle
import androidx.core.view.WindowCompat
import androidx.core.view.WindowInsetsCompat
import androidx.core.view.WindowInsetsControllerCompat
import com.google.androidgamesdk.GameActivity

/**
 * Attivita' di Atlante: tutta l'interfaccia e il rendering sono nel codice Rust
 * (`android_main` in crates/atlante-app). Qui si carica la libreria nativa e si
 * configura la modalita' a bordo a bordo; gli inset li legge il codice nativo.
 */
class MainActivity : GameActivity() {

    companion object {
        init {
            System.loadLibrary("atlante_app")
        }
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        // A bordo a bordo: il contenuto disegna sotto barre di stato e navigazione.
        WindowCompat.setDecorFitsSystemWindows(window, false)
        super.onCreate(savedInstanceState)
    }

    override fun onWindowFocusChanged(hasFocus: Boolean) {
        super.onWindowFocusChanged(hasFocus)
        if (hasFocus) {
            // Le barre di sistema restano visibili (l'atlante non e' a schermo intero
            // immersivo); si rendono solo trasparenti dal tema.
            val controller = WindowInsetsControllerCompat(window, window.decorView)
            controller.show(WindowInsetsCompat.Type.systemBars())
        }
    }
}
