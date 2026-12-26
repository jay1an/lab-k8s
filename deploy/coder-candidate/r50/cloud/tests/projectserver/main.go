// A loopback fixture for the offline Nextcloud acceptance test. Production
// verifies mountinfo before creating the same handler. Here there is only
// one disposable, unprivileged directory and no external volume.
package main

import (
	"log"
	"net/http"
	"time"

	"lab.example/exchange-dav/internal/exchange"
)

func main() {
	auth, err := exchange.NewAuthManager("auth.json")
	if err != nil {
		log.Fatal(err)
	}
	config, err := exchange.LoadAuthConfig("auth.json")
	if err != nil {
		log.Fatal(err)
	}
	dav, err := exchange.NewProjectServer(auth, "home", "/"+config.NCUID+"/"+config.StorageID)
	if err != nil {
		log.Fatal(err)
	}
	server := &http.Server{
		Addr:              "127.0.0.1:8443",
		Handler:           dav.Handler(),
		ReadHeaderTimeout: 5 * time.Second,
	}
	log.Fatal(server.ListenAndServeTLS("server.crt", "server.key"))
}
