package httpapi

import (
	"encoding/json"
	"github.com/google/uuid"
	"io"
	"lab.internal/lab-policy/internal/auth"
	"lab.internal/lab-policy/internal/model"
	"lab.internal/lab-policy/internal/store"
	"net/http"
	"strings"
)

func (s *Server) trainingEnabled(r *http.Request, owner uuid.UUID) (bool, error) {
	// The legacy deployment flag is not an alternate authorization path
	// on a site using the account directory.
	if !s.studentServicesEnabled() {
		return s.TrainingOwners[owner], nil
	}
	return s.Store.StudentTraining(r.Context(), owner)
}

func (s *Server) trainingScope() store.TrainingScope {
	return store.TrainingScope{ManagedStudents: s.studentServicesEnabled(), Owners: s.TrainingOwners, Claims: s.PublicVolumeClaims, ExchangeEnabled: s.ExchangeEnabled}
}

func readTraining(w http.ResponseWriter, r *http.Request, target any, size int64) bool {
	decoder := json.NewDecoder(http.MaxBytesReader(w, r.Body, size))
	decoder.DisallowUnknownFields()
	if err := decoder.Decode(target); err != nil || decoder.Decode(new(any)) != io.EOF {
		writeErr(w, r, model.NewError(model.CodeValidationFailed, "invalid training JSON"))
		return false
	}
	return true
}

func trainingID(w http.ResponseWriter, r *http.Request) (uuid.UUID, bool) {
	raw := r.PathValue("id")
	id, err := uuid.Parse(raw)
	if err != nil || id == uuid.Nil || id.String() != raw {
		writeErr(w, r, store.ErrNotFound)
		return uuid.Nil, false
	}
	return id, true
}

func (s *Server) registerTraining(mux publicRoutes) {
	const base = "/api/v2/lab/platform/training/"
	mux.HandleFunc("GET "+base+"capabilities", s.public(func(w http.ResponseWriter, r *http.Request, id *auth.Identity) {
		w.Header().Set("Cache-Control", "private, no-store")
		enabled, err := s.trainingEnabled(r, id.SubjectID)
		if err != nil {
			writeErr(w, r, err)
			return
		}
		exchange := enabled && s.ExchangeEnabled && s.TrainingExchange
		if exchange && s.studentServicesEnabled() {
			binding, err := s.Store.GetExchangeRecord(r.Context(), id.SubjectID)
			if err != nil {
				writeErr(w, r, err)
				return
			}
			exchange = binding.ReadyForUse() && binding.CoderUUID == id.SubjectID
		}
		caps := map[string]any{
			"enabled": enabled, "gpu_type": model.TrainingGPU, "gpu_count": 1,
			"max_minutes": 1440, "max_active": 1,
			"exchange": exchange,
		}
		if enabled && s.TrainingHardware {
			profiles, err := s.Store.TrainingOptions(r.Context(), s.now())
			if err != nil {
				writeErr(w, r, err)
				return
			}
			caps["resume"] = true
			caps["examples"] = []string{"linear"}
			caps["profiles"] = profiles
			caps["launchers"] = []string{"python", "torchrun"}
		}
		writeJSON(w, 200, caps)
	}))
	for _, route := range []string{"GET " + base + "jobs", "GET " + base + "jobs/{id}", "POST " + base + "jobs", "POST " + base + "jobs/{id}/cancel"} {
		mux.HandleFunc(route, func(w http.ResponseWriter, r *http.Request) {
			w.Header().Set("Cache-Control", "private, no-store")
			r.Body = http.MaxBytesReader(w, r.Body, 32768)
			s.public(s.training)(w, r)
		})
	}
}

func (s *Server) training(w http.ResponseWriter, r *http.Request, identity *auth.Identity) {
	owner := identity.SubjectID
	enabled, scopeErr := s.trainingEnabled(r, owner)
	if scopeErr != nil {
		writeErr(w, r, scopeErr)
		return
	}
	if !enabled {
		writeErr(w, r, store.ErrNotFound)
		return
	}
	if _, ok := s.subject(w, r, identity); !ok {
		return
	}
	var result any
	var err error
	status := http.StatusOK
	switch {
	case r.PathValue("id") != "":
		id, ok := trainingID(w, r)
		if !ok {
			return
		}
		if r.Method == http.MethodPost {
			result, err = s.Store.CancelTraining(r.Context(), owner, id, s.now())
		} else {
			result, err = s.Store.TrainingByID(r.Context(), owner, id, s.now())
		}
	case r.Method == http.MethodPost:
		key, e := uuid.Parse(r.Header.Get("Idempotency-Key"))
		if e != nil || key == uuid.Nil {
			writeErr(w, r, model.NewError(model.CodeValidationFailed, "a UUID Idempotency-Key is required"))
			return
		}
		var spec model.TrainingSpec
		if !readTraining(w, r, &spec, 32768) {
			return
		}
		if (spec.HardwareRequested() || spec.Resume != nil) && !s.TrainingHardware {
			writeErr(w, r, model.NewError(model.CodeValidationFailed, "hardware selection unavailable").WithDetail("reason", "training_hardware"))
			return
		}
		if s.TrainingHardware && spec.GPUCount == nil {
			one := 1
			spec.GPUCount = &one
		}
		if spec.UsesExchange() && (!s.ExchangeEnabled || !s.TrainingExchange) {
			writeErr(w, r, model.NewError(model.CodeAccessDenied, "experiment files unavailable").WithDetail("reason", "training_exchange_unavailable"))
			return
		}
		if !s.trainingScope().InputAllowed(owner, spec) {
			writeErr(w, r, model.NewError(model.CodeAccessDenied, "public input unavailable").WithDetail("reason", "training_input_unavailable"))
			return
		}
		submit := s.Store.SubmitTraining
		if s.studentServicesEnabled() {
			submit = s.Store.SubmitStudentTraining
		}
		result, err = submit(r.Context(), owner, key, spec, s.now())
		status = http.StatusCreated
	default:
		limit, cursor := limitCursor(r)
		jobs, next, e := s.Store.TrainingHistoryPage(r.Context(), owner, limit, cursor)
		result, err = page(jobs, next), e
	}
	if err != nil {
		writeErr(w, r, err)
		return
	}
	writeJSON(w, status, result)
}

func (s *Server) registerTrainingRuntime(mux *http.ServeMux) {
	const base = "/internal/v1/training/"
	for _, route := range []string{"POST " + base + "poll", "GET " + base + "jobs/{id}", "POST " + base + "jobs/{id}/report"} {
		mux.HandleFunc(route, s.service("runtime")(s.trainingRuntime))
	}
}

func (s *Server) trainingRuntime(w http.ResponseWriter, r *http.Request, _ *auth.Identity) {
	w.Header().Set("Cache-Control", "no-store")
	var result any
	var err error
	scope := s.trainingScope()
	if strings.HasSuffix(r.URL.Path, "/poll") {
		plans, e := s.Store.PollTraining(r.Context(), scope, s.now())
		result, err = map[string]any{"items": plans}, e
	} else {
		id, ok := trainingID(w, r)
		if !ok {
			return
		}
		if r.Method == http.MethodPost {
			var report model.TrainingReport
			if !readTraining(w, r, &report, 131072) {
				return
			}
			plan, e := s.Store.ReportTraining(r.Context(), id, scope, report, s.now())
			if e == nil && plan.GPUPodChanged {
				// Never delay Runtime or refund a card on a report alone.
				select {
				case s.gpuRefresh <- struct{}{}:
				default:
				}
			}
			result, err = plan, e
		} else {
			result, err = s.Store.TrainingPlan(r.Context(), id, scope, s.now())
		}
	}
	if err != nil {
		writeErr(w, r, err)
		return
	}
	writeJSON(w, http.StatusOK, result)
}
