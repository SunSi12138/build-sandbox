using System.Globalization;

namespace StreetEcoTool;

public sealed partial class Store
{
    public DashboardDto GetDashboard(DateOnly? asOf = null)
    {
        lock (_gate)
        {
            var date = asOf ?? DateOnly.FromDateTime(DateTime.Today);
            var today = date.ToString("yyyy-MM-dd", CultureInfo.InvariantCulture);
            var through = date.AddDays(3).ToString("yyyy-MM-dd", CultureInfo.InvariantCulture);
            int overdue, soon, awaiting;
            using (var count = Command("""
                SELECT COUNT(*) FILTER (WHERE deadline<$today),
                    COUNT(*) FILTER (WHERE deadline BETWEEN $today AND $through),
                    COUNT(*) FILTER (WHERE status='feedback')
                FROM active_issues WHERE status<>'closed'
                """, null, ("$today", today), ("$through", through)))
            using (var row = count.ExecuteReader())
            {
                row.Read();
                overdue = row.GetInt32(0);
                soon = row.GetInt32(1);
                awaiting = row.GetInt32(2);
            }
            IssueReminderGroupDto Reminders(int count, string condition) =>
                new(count, count == 0 ? [] : ReadIssueList("WHERE x.status<>'closed' AND " + condition +
                    " ORDER BY x.deadline,x.rowid LIMIT 8;", today, [("$through", through)]));

            (string Name, object? Value)[] dates = [
                ("$today", today),
                ("$week", ReminderRules.PeriodStart("weekly", date)!.Value.ToString("yyyy-MM-dd", CultureInfo.InvariantCulture)),
                ("$month", ReminderRules.PeriodStart("monthly", date)!.Value.ToString("yyyy-MM-dd", CultureInfo.InvariantCulture)),
                ("$quarter", ReminderRules.PeriodStart("quarterly", date)!.Value.ToString("yyyy-MM-dd", CultureInfo.InvariantCulture))
            ];
            int missed;
            using (var count = Command("SELECT COUNT(*) FROM points p WHERE " + MissedPointsSql, null, dates))
                missed = Convert.ToInt32(count.ExecuteScalar());
            var points = new List<PointDto>();
            using (var command = Command(PointSelect + " WHERE " + MissedPointsSql + " ORDER BY p.name,p.rowid LIMIT 5;", null, dates))
            using (var rows = command.ExecuteReader())
                while (rows.Read()) points.Add(ReadPoint(rows));

            var todo = ReadInspectionList("""
                JOIN (
                    SELECT inspection_id, MIN(deadline) AS nearest,
                        COUNT(*) FILTER (WHERE status='pending') AS pending
                    FROM active_issues WHERE status<>'closed' GROUP BY inspection_id
                ) reminder ON reminder.inspection_id=n.id
                ORDER BY CASE WHEN reminder.nearest<$today THEN 0 WHEN reminder.nearest<=$through THEN 1
                    WHEN reminder.pending=0 THEN 2 ELSE 3 END,
                    reminder.nearest,n.inspection_date DESC,n.rowid DESC LIMIT 5
                """, [("$through", through)], today);
            var recent = ReadInspectionList("ORDER BY n.inspection_date DESC,n.rowid DESC LIMIT 5;", [], today);
            return new(today, Reminders(overdue, "x.deadline<$today"),
                Reminders(soon, "x.deadline BETWEEN $today AND $through"), Reminders(awaiting, "x.status='feedback'"),
                new(missed, [.. points]), todo, recent);
        }
    }

    public bool SeedDemo()
    {
        lock (_gate)
        {
            using (var existing = Command("SELECT (SELECT COUNT(*) FROM points)+(SELECT COUNT(*) FROM inspections)+(SELECT COUNT(*) FROM communities);"))
                if (Convert.ToInt32(existing.ExecuteScalar()) > 0) return false;
            var settings = GetSettings();
            SaveSettings(settings with
            {
                StreetName = settings.StreetName.Length == 0 ? "示例街道办事处" : settings.StreetName,
                IssuingUnit = settings.IssuingUnit.Length == 0 ? "示例街道办事处" : settings.IssuingUnit,
                DefaultInspector = settings.DefaultInspector.Length == 0 ? "环保工作人员" : settings.DefaultInspector
            });
            var east = SaveCommunity(null, new("东苑社区", "东苑社区居民委员会"));
            var west = SaveCommunity(null, new("西河社区", "西河社区居民委员会"));
            var types = GetPointTypes();
            string Type(string name) => types.First(type => type.Name == (name switch { "餐饮油烟" or "小散乱污" => "建筑物", "工地扬尘" => "地块", "河道水体" or "垃圾堆放" => "公共区域", _ => "其他" })).Id;
            var restaurant = SavePoint(null, new("惠民早餐店", east.Id, Type("餐饮油烟"), "建设路 12 号", "张店长", "13800000000", "weekly", "示例数据，仅供试用。"));
            var construction = SavePoint(null, new("建设路改造工地", east.Id, Type("工地扬尘"), "建设路与和平路交叉口", "李负责人", "13800000001", "weekly"));
            var river = SavePoint(null, new("中心河西河桥段", west.Id, Type("河道水体"), "西河桥至滨河步道段", "王联系人", "13800000002", "monthly"));
            var rubbish = SavePoint(null, new("西河便民垃圾收集点", west.Id, Type("垃圾堆放"), "西河路 36 号旁", "刘联系人", "13800000003", "weekly"));
            _ = SavePoint(null, new("旧厂房仓储点", east.Id, Type("小散乱污"), "工业路 8 号", "", "", "quarterly"));
            _ = SavePoint(null, new("已停用示例点位", west.Id, Type("其他"), "示例巷 5 号", "", "", "weekly", "已停用点位不纳入周期提醒。", true));
            string Day(int offset) => DateTime.Today.AddDays(offset).ToString("yyyy-MM-dd", CultureInfo.InvariantCulture);
            var inspector = GetSettings().DefaultInspector;
            CreateInspection(new(restaurant.Id, Today, inspector, "normal", "油烟净化设施已正常运行，清洗台账齐全。"));
            var problem = CreateInspection(new(construction.Id, Day(-7), inspector, "issues", "现场排查发现两项问题。", "示例-2026-001",
                [new("裸露土方覆盖不到位，周边有明显扬尘。", "及时覆盖裸土，落实洒水降尘措施。", Day(-2)),
                 new("出入口车辆冲洗设施需维护。", "检修冲洗设施并保持路面整洁。", Day(2))]));
            RecordFeedback(problem.Issues[1].Id, new(Day(-1), "社区反馈已安排维修，待现场复查。", Revision: problem.Issues[1].Revision));
            var water = CreateInspection(new(river.Id, Day(-12), inspector, "issues", "河岸局部发现杂物。", "",
                [new("河岸有零散生活垃圾。", "清理河岸垃圾并加强日常巡查。", Day(-5))]));
            RecordFeedback(water.Issues[0].Id, new(Day(-8), "已完成河岸清理。", Revision: water.Issues[0].Revision));
            ReviewAndClose(water.Issues[0].Id, new(Day(-7), "现场复查清理到位，予以闭环。", Revision: GetIssue(water.Issues[0].Id).Revision));
            CreateInspection(new(rubbish.Id, Day(-6), inspector, "issues", "", "",
                [new("垃圾收集点周边散落杂物，部分垃圾桶盖未关闭。", "清扫周边环境并规范垃圾桶使用。", Today)]));
            CreateInspection(new(null, Today, inspector, "issues", Issues: [new("巷口有散落垃圾。", "清理散落垃圾。", Day(5))],
                NewPoint: new("东苑北巷临时排查点", east.Id, Type("垃圾堆放"), "东苑北巷路口", Longitude: 88.893426, Latitude: 29.274331)));
            CreateInspection(new(restaurant.Id, Day(-14), inspector, "normal"));
            SaveCampaign(null, new("西河沿岸卫生大扫除", GetCampaignTypes()[0].Id, river.Id, Day(-2),
                "清扫河岸步道，清运积存垃圾。", Organizer: GetSettings().IssuingUnit, Participants: "社区工作人员及志愿者", ParticipantCount: 24,
                VehicleCount: 2, GarbageTons: 1.25m, AreaSqm: 1200m, Outcome: "河岸步道清理完成。"));
            return true;
        }
    }
}
