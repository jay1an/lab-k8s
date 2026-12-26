module lab.example.org/lab-runtime

go 1.24

require (
	lab.internal/resource-accounting v0.0.0
	lab.internal/training-hardware v0.0.0
)

replace (
	lab.internal/resource-accounting => ../resource-accounting
	lab.internal/training-hardware => ../training-hardware
)
