// Render a synthetic dispatch for schema checks. No cluster connection.
package main

import (
	"encoding/json"
	"os"

	"lab.example.org/lab-runtime/internal/policy"
	"lab.example.org/lab-runtime/internal/training"
)

func main() {
	if len(os.Args) == 2 && os.Args[1] == "--runner" {
		if _, err := os.Stdout.WriteString(training.RunnerSource()); err != nil {
			panic(err)
		}
		return
	}
	var p policy.TrainingPlan
	if err := json.NewDecoder(os.Stdin).Decode(&p); err != nil {
		panic(err)
	}
	job, err := training.Build(p, true)
	if err != nil {
		panic(err)
	}
	if err := json.NewEncoder(os.Stdout).Encode(job); err != nil {
		panic(err)
	}
}
