package httpapi

import (
	"net/http"
	"slices"

	"lab.internal/lab-policy/internal/auth"
	"lab.internal/lab-policy/internal/store"
)

// Report configured workspace access, not the state of any running pod or
// Nextcloud session. Never send the directory binding or its identifiers.
type storageAccess struct {
	ExchangeBytes int64            `json:"exchange_bytes"`
	ExchangeUsage *PublicDiskUsage `json:"exchange_usage,omitempty"`
	CloudExchange *bool            `json:"cloud_exchange,omitempty"`
	Projects      *bool            `json:"projects,omitempty"`
	Datasets      bool             `json:"datasets"`
	Models        bool             `json:"models"`
}

func (s *Server) handleMyStorageAccess(w http.ResponseWriter, r *http.Request, id *auth.Identity) {
	noStore(w)
	claims := s.PublicVolumeClaims[id.SubjectID]
	view := storageAccess{
		Datasets: slices.Contains(claims, "datasets"),
		Models:   slices.Contains(claims, "models"),
	}
	if s.ExchangeEnabled {
		rec, err := s.Store.GetExchangeRecord(r.Context(), id.SubjectID)
		if err != nil {
			writeErr(w, r, err)
			return
		}
		if rec.ReadyForUse() && rec.CoderUUID == id.SubjectID {
			view.ExchangeBytes = store.ExchangeCapacityBytes
			view.ExchangeUsage = exchangeReading(s.diskFile(), rec, id.SubjectID, s.now().UTC())
		}
	}
	if s.studentServicesEnabled() {
		cloud, projects, err := s.Store.StudentCloudAccess(r.Context(), id.SubjectID)
		if err != nil {
			writeErr(w, r, err)
			return
		}
		cloud = cloud && view.ExchangeBytes > 0
		view.CloudExchange, view.Projects = &cloud, &projects
	}
	writeJSON(w, http.StatusOK, view)
}
