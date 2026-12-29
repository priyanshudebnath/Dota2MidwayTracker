
package main

import (
	"encoding/json"
	"log"
	"net/http"
	"os"

	dota2 "github.com/paralin/go-dota2"
	"github.com/paralin/go-steam"
	"github.com/sirupsen/logrus"
)

var steamClient *steam.Client
var dotaClient *dota2.Dota2

var steamConnected bool

func healthHandler(w http.ResponseWriter, r *http.Request) {
	w.Header().Set("Content-Type", "application/json")

	json.NewEncoder(w).Encode(map[string]interface{}{
		"status":          "online",
		"steam_connected": steamConnected,
		"dota_registered": dotaClient != nil,
	})
}

func main() {
	log.Println("Starting Go Steam test service...")

	logger := logrus.New()
	logger.SetLevel(logrus.InfoLevel)

	steamClient = steam.NewClient()

	// Register Dota before connecting.
	dotaClient = dota2.New(steamClient, logger)

	// Continuously consume Steam events.
	go func() {
		for event := range steamClient.Events() {
			log.Printf("Steam event: %T", event)

			switch event.(type) {
			case *steam.ConnectedEvent:
				steamConnected = true

			case *steam.DisconnectedEvent:
				steamConnected = false
			}
		}
	}()

	http.HandleFunc("/health", healthHandler)

	port := os.Getenv("PORT")
	if port == "" {
		port = "8080"
	}

	log.Println("HTTP server listening on port", port)

	log.Fatal(http.ListenAndServe(":"+port, nil))
}
