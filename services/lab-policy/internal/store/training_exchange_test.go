package store_test

import (
	"encoding/json"
	"strings"
	"testing"

	"github.com/google/uuid"
	"lab.internal/lab-policy/internal/model"
)

func (x *trainingTest) bindExchange() {
	x.Helper()
	storage := strings.ReplaceAll(uuid.NewString(), "-", "")
	pvc := uuid.NewString()
	x.sql(`INSERT INTO exchange_bindings(storage_id, issuer, subject, coder_user_id, nc_uid, posix_uid, claim, namespace,
		identity_active, group_present, enabled, generation, phase, capacity_bytes, pvc_uid, volume_handle)
		VALUES($1,'lab','student',$2,'cloud-student',10001,$3,$4,true,true,true,2,'ready',10737418240,$5,$6)`,
		storage, x.owner, "exchange-"+storage, model.NamespaceFor(x.owner), pvc, "pvc-"+pvc)
	x.scope.ExchangeEnabled = true
}

func TestTrainingExchangePin(t *testing.T) {
	x := training(t)
	x.spec.ProjectSource, x.spec.InputSource = "exchange", "exchange"
	x.spec.Input = "项目/vision/训练 数据"
	if _, err := x.st.SubmitTraining(x.ctx, x.owner, uuid.New(), x.spec, x.now); err == nil {
		t.Fatal("missing binding")
	}
	x.bindExchange()
	x.queue()
	p := x.poll("starting")
	if p.Exchange == nil || p.Exchange.Generation != 2 || p.Exchange.VolumeHandle != "pvc-"+p.Exchange.PVCUID {
		t.Fatal("plan missing the original binding")
	}
	r := x.bind("train")
	history, err := x.st.TrainingHistory(x.ctx, x.owner)
	x.check(err)
	body, err := json.Marshal(history)
	x.check(err)
	if history[0].Spec.InputSource != "exchange" || history[0].Spec.ProjectSource != "exchange" ||
		strings.Contains(string(body), p.Exchange.StorageID) || strings.Contains(string(body), p.Exchange.PVCUID) {
		t.Fatal("history must only contain user-facing sources")
	}
	// Revocation must stop the task and retain the old pin until cleanup.
	x.sql(`UPDATE exchange_bindings SET generation=generation+1,group_present=false,enabled=false,phase='revoked' WHERE coder_user_id=$1`, x.owner)
	stopping := x.poll("stopping")
	if stopping.Reason != "access_changed" || stopping.Exchange == nil || *stopping.Exchange != *p.Exchange {
		t.Fatal("volume identity lost during retirement")
	}
	x.balance(1000, 1, 0)
	r.Event = "retired"
	if x.report(r).Status != "cancelled" {
		t.Fatal("revoked job not cancelled")
	}
	x.balance(0, 0, 1)
}

func TestTrainingExchangeRechecks(t *testing.T) {
	for _, change := range []string{"generation=generation+1", "pvc_uid=gen_random_uuid()::text", "posix_uid=12345", "phase='revoked'", "manual_revoked=true,enabled=false", "disabled"} {
		t.Run(change, func(t *testing.T) {
			x := training(t)
			x.bindExchange()
			x.spec.InputSource, x.spec.Input = "exchange", "train"
			x.queue()
			if change == "disabled" {
				x.scope.ExchangeEnabled = false
			} else {
				x.sql(`UPDATE exchange_bindings SET `+change+` WHERE coder_user_id=$1`, x.owner)
			}
			x.poll("")
			j, err := x.st.TrainingByID(x.ctx, x.owner, x.id, x.now)
			x.check(err)
			if j.Status != "cancelled" || j.Reason != "access_changed" {
				t.Fatal("queued input retargeted")
			}
			x.balance(0, 0, 1)
		})
	}
}

func TestTrainingExchangePaths(t *testing.T) {
	spec := model.TrainingSpec{Project: "vision", Script: "src/train.py", Input: "vision/src", Minutes: 20, CPU: 1, MemoryGiB: 2}
	if spec.Validate() == nil {
		t.Fatal("input shadows script")
	}
	spec.InputSource = "exchange"
	if spec.Validate() != nil {
		t.Fatal("same names on different disks must be independent")
	}
	for _, src := range []string{"root", "files", "/exchange", "DATASETS", ".."} {
		spec.InputSource = src
		if spec.Validate() == nil {
			t.Fatal("unknown input source")
		}
	}
	spec.InputSource = "exchange"
	spec.Input = ""
	if spec.Validate() == nil {
		t.Fatal("empty experiment path")
	}
	spec.InputSource = ""
	spec.ProjectSource = "other"
	if spec.Validate() == nil {
		t.Fatal("unknown project source")
	}
}
