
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

func healthHandler(w http.ResponseWriter, r *http.Request) {
	w.Header().Set("Content-Type", "application/json")

	json.NewEncoder(w).Encode(map[string]interface{}{
		"status":                 "online",
		"steam_client_created":   steamClient != nil,
		"dota_handler_registered": dotaClient != nil,
		"steam_connected":        steamClient != nil && steamClient.Connected(),
	})
}

func main() {
	log.Println("Starting Go Steam test service...")

	// Create the Steam client.
	steamClient = steam.NewClient()

	// Register Dota's Game Coordinator handler.
	logger := logrus.New()
	logger.SetLevel(logrus.InfoLevel)

	dotaClient = dota2.New(steamClient, logger)

	http.HandleFunc("/health", healthHandler)

	port := os.Getenv("PORT")
	if port == "" {
		port = "8080"
	}

	log.Println("HTTP server listening on port", port)

	log.Fatal(http.ListenAndServe(":"+port, nil))
}
