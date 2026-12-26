"""Names that the standard library of a language gives to its own methods.

A call on something unknown, such as ``x.close()``, says nothing about a class of the repository that happens to be the
only one with a method of that name. Compared in lower case and without underscores.
"""

from __future__ import annotations

import datetime
import io
import pathlib
import re
import subprocess
import threading
from collections import Counter, OrderedDict, defaultdict, deque

_PYTHON = {n for t in (str, bytes, bytearray, list, dict, set, frozenset, tuple, int, float, complex, object, BaseException, type(lambda: 0), datetime.datetime, datetime.timedelta, io.StringIO, io.BufferedReader, io.TextIOWrapper, pathlib.Path,
                       re.Pattern, re.Match, subprocess.Popen, threading.Thread, threading.Event, type(threading.Lock()), Counter, OrderedDict, defaultdict, deque) for n in dir(t) if n[:2] != "__"}

_WORDS = {
    "python": "acquire release put get_nowait put_nowait task_done submit result cancel done exception cursor fetchone fetchall fetchmany commit rollback executemany getlogger debug warning critical exception add_argument parse_args "
              "getvalue urlopen request response headers cookies assertequal asserttrue status_code raise_for_status iter_content setup teardown run_until_complete create_task gather send throw close",
    "js": "at concat copywithin entries every fill filter find findindex findlast flat flatmap foreach includes indexof join keys lastindexof map pop push reduce reduceright reverse shift slice some sort splice tosorted unshift values with charat charcodeat codepointat "
          "endswith localecompare match matchall normalize padend padstart repeat replace replaceall search split startswith substring substr tolowercase touppercase trim trimend trimstart tostring valueof tofixed toprecision toexponential tolocalestring tojson hasownproperty isprototypeof "
          "getdate getday getfullyear gethours getminutes getmonth getseconds gettime gettimezoneoffset setdate setfullyear sethours setmonth settime toisostring tolocaledatestring tolocaletimestring then catch finally resolve reject all race allsettled apply bind call exec test "
          "has set get delete clear size add foreach next return throw addeventlistener removeeventlistener dispatchevent preventdefault stoppropagation stopimmediatepropagation getattribute setattribute removeattribute hasattribute queryselector queryselectorall getelementbyid "
          "getelementsbyclassname getelementsbytagname appendchild removechild insertbefore replacechild clonenode closest matches contains focus blur click scrollintoview getboundingclientrect createelement createtextnode append prepend remove before after toggle item getitem setitem removeitem "
          "json text blob arraybuffer formdata clone abort open send close write read pipe unpipe pause resume destroy end cork setencoding emit on once off addlistener removelistener removealllisteners listeners listenercount setmaxlisteners listen address ref unref settimeout "
          "log error warn info debug trace table group time assert dir subscribe unsubscribe observe unobserve disconnect postmessage start stop reset update render status type attr css html val data parent children siblings show hide fadein fadeout animate ajax",
    "java": "equals hashcode tostring getclass notify notifyall wait clone finalize compareto compare length charat isempty isblank substring indexof lastindexof contains startswith endswith replace replaceall split trim strip tolowercase touppercase matches format valueof join concat chars lines repeat "
            "add addall remove removeall removeif retainall clear size iterator stream parallelstream toarray get set sublist sort put putall putifabsent getordefault computeifabsent computeifpresent compute merge containskey containsvalue keyset values entryset getkey getvalue setvalue push pop peek poll offer element "
            "addfirst addlast getfirst getlast removefirst removelast map filter flatmap foreach collect reduce anymatch allmatch nonematch findfirst findany count distinct limit skip max min sorted boxed maptoint maptoobj sum average ispresent orelse orelseget orelsethrow ifpresent of ofnullable empty "
            "run call start join interrupt isinterrupted sleep submit execute shutdown awaittermination invokeall close flush read write readline readlines ready mark reset append insert delete deletecharat reverse setlength getmessage getcause getstacktrace printstacktrace getlocalizedmessage addsuppressed "
            "println print printf name ordinal intvalue longvalue doublevalue booleanvalue parseint getname getsimplename getmethod getfield newinstance isinstance cast getid getbytes tochararray next hasnext nextint nextline exists isdirectory isfile listfiles mkdir mkdirs getpath getabsolutepath tofile topath resolve "
            "getparent now plus minus plusdays minusdays isbefore isafter lock unlock trylock await signal signalall countdown getandincrement incrementandget compareandset accept test apply andthen negate builder build",
    "kotlin": "let also apply run with takeif takeunless use map filter foreach associate associateby groupby sortedby sumof any all none first last firstornull lastornull single joinstring tolist toset tomap tomutablelist plus minus copy component1 component2 launch async await collect emit tostring equals hashcode",
    "csharp": "equals gethashcode tostring gettype dispose disposeasync close open read readasync write writeasync writeline readline readtoend flush flushasync copyto copytoasync seek add addrange remove removeat removeall removerange clear contains containskey containsvalue trygetvalue tryadd indexof insert insertrange count "
              "find findall findindex exists foreach sort reverse toarray tolist todictionary tohashset asenumerable asqueryable where select selectmany first firstordefault single singleordefault last lastordefault any all sum max min average orderby orderbydescending thenby groupby join distinct skip take union intersect except "
              "concat zip aggregate cast oftype split trim trimstart trimend substring replace startswith endswith toupper tolower toupperinvariant tolowerinvariant padleft padright format compareto compare parse tryparse invoke begininvoke endinvoke getawaiter configureawait wait getresult whenall whenany run start stop "
              "delay cancel cancelafter next nextdouble getenumerator movenext current getvalue setvalue getproperty getproperties getmethod append appendline appendformat firstordefaultasync tolistasync savechanges savechangesasync include asnotracking log loginformation logwarning logerror logdebug",
    "go": "error string gostring len less swap push pop read write close open flush seek readat writeat readfrom writeto readbyte readrune readstring readbytes readline writebyte writerune writestring print printf println sprintf scan text bytes err format lock unlock rlock runlock trylock wait done add load store delete range "
          "compareandswap do get set put header headers status statuscode body cookie cookies parseform formvalue servehttp handle handlefunc listenandserve shutdown query queryrow exec prepare begin commit rollback next columns ping stat name size mode modtime isdir sys unix unixnano sub before after equal truncate round year month day "
          "hour minute second nanosecond weekday duration seconds minutes hours milliseconds reset stop elem kind type field numfield method nummethod interface isnil isvalid isvalue value index int float bool call context deadline cancel marshal unmarshal encode decode marshaljson unmarshaljson marshaltext unmarshaltext unwrap is as errorf "
          "fatal fatalf log logf skip helper run cleanup parallel fail failnow setenv match matchstring findstring findstringsubmatch replaceall replaceallstring split accept addr dial setdeadline",
    "rust": "new default clone cloned copied to_string to_owned into from try_from try_into as_ref as_mut as_str as_bytes as_slice as_ptr borrow borrow_mut deref deref_mut drop fmt eq ne cmp partial_cmp hash len is_empty push push_str pop insert remove clear contains contains_key get get_mut get_or_insert_with entry or_insert or_insert_with "
            "or_default keys values values_mut iter iter_mut into_iter next next_back peek peekable map map_err map_or map_or_else and_then or_else ok ok_or ok_or_else err unwrap unwrap_or unwrap_or_else unwrap_or_default unwrap_err expect expect_err is_some is_none is_ok is_err is_some_and take replace filter filter_map flat_map flatten fold "
            "reduce any all find find_map position enumerate zip chain rev skip take_while skip_while step_by sum product min max min_by max_by count last nth collect partition for_each inspect sort sort_by sort_by_key sort_unstable dedup reverse extend extend_from_slice append drain retain truncate split split_at split_whitespace lines chars bytes "
            "char_indices trim trim_start trim_end trim_matches starts_with ends_with strip_prefix strip_suffix parse to_lowercase to_uppercase repeat join concat first first_mut last_mut binary_search windows chunks read read_to_string read_to_end read_line read_exact write write_all write_str write_fmt flush seek lock try_lock send recv try_recv "
            "spawn poll await wake elapsed duration_since as_secs as_millis checked_add checked_sub saturating_add saturating_sub wrapping_add pow abs path file_name extension exists is_file is_dir parent display with_extension open create args arg output status kill wait env source description to_vec into_boxed_slice into_inner "
            "downcast_ref type_id serialize deserialize load store fetch_add swap compare_exchange capacity reserve shrink_to_fit with_capacity build finish",
    "ruby": "each each_with_index each_with_object each_pair each_key each_value each_slice each_cons map collect flat_map select filter reject find detect find_all find_index inject reduce sum min max min_by max_by minmax sort sort_by group_by partition zip any? all? none? one? count first last take drop take_while drop_while include? member? empty? "
            "nil? blank? present? presence size length push pop shift unshift append prepend insert concat delete delete_at delete_if compact flatten uniq reverse rotate sample shuffle join index rindex slice slice! values_at dig fetch store key key? keys value? values has_key? merge merge! update to_h to_a to_s to_str to_i to_f to_sym to_proc to_json "
            "inspect hash eql? equal? instance_of? is_a? kind_of? respond_to? send public_send __send__ method methods call yield new dup clone freeze frozen? tap then instance_variable_get instance_variable_set define_method class superclass ancestors name upcase downcase capitalize swapcase strip lstrip rstrip chomp chop chars bytes lines split sub sub! "
            "gsub gsub! tr match match? scan start_with? end_with? format ljust rjust center succ next times upto downto step round floor ceil abs zero? positive? negative? even? odd? divmod between? clamp read write puts print printf gets close closed? open flush rewind each_line readlines now strftime parse year month day hour min sec "
            "raise rescue message backtrace full_message lock unlock synchronize value alive? start stop run save save! create create! destroy destroy_all delete_all where order limit offset includes joins pluck ids find_by find_by! find_or_create_by valid? invalid? errors reload transaction commit rollback execute",
    "php": "getmessage getcode getprevious getfile getline gettrace gettraceasstring __tostring __construct __destruct __call __get __set __isset __unset __invoke format modify add sub diff gettimestamp settimezone settime setdate query prepare execute fetch fetchall fetchcolumn fetchobject bindparam bindvalue rowcount lastinsertid begintransaction commit "
           "rollback quote exec close count current key next rewind valid seek offsetget offsetset offsetexists offsetunset getiterator getarraycopy append toarray tojson jsonserialize serialize unserialize push pop shift unshift isempty top enqueue dequeue insert extract attach detach contains map filter each reduce first last all get set has put forget "
           "pluck where wherein orderby groupby join select find findorfail firstorfail save create update delete destroy with load fresh refresh sum max min avg paginate exists value keys values merge implode sort sortby reverse slice take skip chunk collect isnotempty handle send response redirect back route view render json header status "
           "getname getmethod getproperty newinstance invoke bind bindto call open read write flush eof",
    "swift": "append insert remove removeall removelast removefirst contains first last map compactmap flatmap filter reduce foreach sorted sort reversed joined split enumerated zip count isempty index firstindex min max prefix suffix dropfirst droplast hasprefix hassuffix lowercased uppercased replacingoccurrences trimmingcharacters components "
             "description hash encode decode resume cancel suspend async sync wait signal lock unlock addsubview removefromsuperview reloaddata dismiss present addtarget addobserver removeobserver post sink store send receive assign layoutsubviews viewdidload viewwillappear dequeuereusablecell",
    "dart": "add addall remove removeat removelast removewhere clear contains containskey foreach map where any every expand fold reduce first last tolist toset join sort insert indexof sublist split trim substring replaceall startswith endswith tolowercase touppercase padleft tostring compareto then catcherror whencomplete listen cancel close "
            "pause resume dispose initstate setstate build createstate didchangedependencies didupdatewidget addlistener removelistener notifylisteners forward reverse stop reset pop push",
    "scala": "map flatmap filter filternot foreach foldleft foldright fold reduce collect find exists forall headoption lastoption getorelse isempty nonempty isdefined tolist toseq toset tomap mkstring zip zipwithindex groupby sortby sortwith take drop head tail last size length contains apply unapply equals hashcode tostring copy andthen compose recover "
             "oncomplete",
    "c": "size length begin end cbegin cend rbegin rend empty clear push_back emplace_back pop_back push_front pop_front front back at insert emplace erase find count reserve resize capacity data c_str append substr compare swap get reset release lock unlock try_lock join detach what str open close read write flush good fail eof seekg tellg first second "
         "load store exchange fetch_add wait notify_one notify_all top push pop key value contains merge sort reverse unique remove assign",
    "lua": "insert remove concat sort gsub gmatch match find sub format rep len lower upper byte char read write close lines seek flush new init",
}


def _bare(name: str) -> str:
    return name.lower().replace("_", "")


COMMON: dict[str, frozenset[str]] = {k: frozenset(map(_bare, v.split())) for k, v in _WORDS.items()}
COMMON["python"] |= frozenset(map(_bare, _PYTHON))
COMMON["jvm"] = COMMON["java"] | COMMON["kotlin"] | COMMON["scala"]


def is_common(family: str, name: str) -> bool:
    return _bare(name) in COMMON.get(family, ())
