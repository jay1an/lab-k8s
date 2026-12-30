package gpuhistory

import (
	"errors"
	"time"
)

var labTime = time.FixedZone("UTC+8", 8*60*60)

func midnight(t time.Time) time.Time {
	y, m, d := t.In(labTime).Date()
	return time.Date(y, m, d, 0, 0, 0, 0, labTime)
}

func FirstDay(t time.Time) time.Time { return midnight(t).AddDate(0, 0, 1-RetentionDays) }

type Interval struct {
	Start time.Time `json:"start"`
	End   time.Time `json:"end"`
}

type Window struct {
	Grain     string
	Date      string
	Intervals []Interval
	Selection Interval
	Previous  string
	Next      string
	Earliest  time.Time
}

// Windows always use the lab calendar. Date selects the final calendar
// bucket (the entire local day in an hourly view). Focus is the absolute
// bucket start, not an index that could silently shift at midnight.
func NewWindow(now time.Time, grain, date, focus string) (Window, error) {
	bad := errors.New("invalid GPU history range")
	today := midnight(now)
	last := today
	if date != "" {
		t, err := time.ParseInLocation(time.DateOnly, date, labTime)
		if err != nil || t.After(today) || t.Before(FirstDay(now)) {
			return Window{}, bad
		}
		last = t
	}
	if grain == "" {
		grain = "day"
	}
	w := Window{Grain: grain, Date: last.Format(time.DateOnly), Earliest: FirstDay(now)}
	var start time.Time
	var count, months, days int
	var hours time.Duration
	switch grain {
	case "hour":
		start, count, hours = last, 24, time.Hour
	case "day":
		start, count, days = last.AddDate(0, 0, -13), 14, 1
	case "week":
		fromMonday := (int(last.Weekday()) + 6) % 7
		monday := last.AddDate(0, 0, -fromMonday)
		start, count, days = monday.AddDate(0, 0, -11*7), 12, 7
	case "month":
		start, count, months = last.AddDate(0, -11, 1-last.Day()), 12, 1
	default:
		return Window{}, bad
	}
	step := func(t time.Time, n int) time.Time {
		return t.AddDate(0, n*months, n*days).Add(time.Duration(n) * hours)
	}
	end := step(start, count)
	w.Selection = Interval{start, end}
	if start.After(w.Earliest) {
		w.Previous = start.AddDate(0, 0, -1).Format(time.DateOnly)
	}
	if !end.After(today) {
		next := step(end, count).AddDate(0, 0, -1)
		if next.After(today) {
			next = today
		}
		w.Next = next.Format(time.DateOnly)
	}
	for i := 0; i < count; i++ {
		p := Interval{step(start, i), step(start, i+1)}
		w.Intervals = append(w.Intervals, p)
		if focus != "" && p.Start.Format(time.RFC3339) == focus && !p.Start.After(now) && p.End.After(w.Earliest) {
			w.Selection = p
			focus = ""
		}
	}
	if focus != "" {
		return Window{}, bad
	}
	return w, nil
}
